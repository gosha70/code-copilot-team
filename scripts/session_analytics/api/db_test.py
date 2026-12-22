# session_analytics.api.db_test — connection probe for Settings "Test
# Connection". Pure DB; returns a JSON-ready ok/error result.
#
# SECURITY (#100): this endpoint accepts a CALLER-SUPPLIED DSN, so its
# response must never carry driver exception text — a real Postgres failure
# reads like `connection to server at "db.internal" (10.0.0.5), port 5432
# failed: FATAL: password authentication failed for user "admin"`, which
# would hand a caller hostnames, IPs, ports and usernames (CodeQL
# py/stack-trace-exposure). Every failure is therefore classified into the
# closed set in ``constants.PROBE_ERROR_MESSAGES``, and the response carries
# ONLY those curated strings. The exception is READ for classification and
# LOGGED in full — it is never echoed.

from __future__ import annotations

import ipaddress
import logging
import os
import re
from functools import lru_cache
from typing import Any, Optional, Sequence, Union
from urllib.parse import parse_qsl, urlsplit

from .. import constants as C
from ..relational.db import (
    DIALECT_POSTGRES,
    DIALECT_SQLITE,
    SQLITE_MEMORY,
    SQLITE_MODE_RO,
    SQLITE_MODE_RW,
    Database,
    is_sqlite_dsn,
    sqlite_target,
)

_log = logging.getLogger(__name__)

# Which stage of the probe failed. Type-based rules (ImportError → missing
# driver, ValueError → malformed DSN) are only MEANINGFUL while connecting;
# applying them to a schema-phase failure would tell an operator whose
# connection succeeded that their DSN is malformed.
PHASE_CONNECT = "connect"
PHASE_SCHEMA = "schema"

Signature = Union[str, tuple[str, ...]]


@lru_cache(maxsize=None)
def _word_re(part: str) -> "re.Pattern[str]":
    """Word-boundary matcher for one signature part.

    Bare substring matching is too broad for short tokens: `role` occurs
    inside `role_store` and `payroles`, so a missing DATABASE whose name
    happens to contain those letters would be reported as an auth failure.
    """
    return re.compile(rf"\b{re.escape(part)}\b")


def _matches(signature: Signature, text: str) -> bool:
    """True when ``signature`` matches ``text`` on word boundaries.

    A signature is a phrase, or a TUPLE of phrases that must ALL appear
    (used where the discriminator is which noun accompanies a shared
    phrase — `role … does not exist` vs `database … does not exist`).
    """
    if isinstance(signature, tuple):
        return all(_word_re(part).search(text) for part in signature)
    return bool(_word_re(signature).search(text))


def classify_probe_error(exc: Exception, *, phase: str) -> str:
    """Map a probe failure to one ``constants.PROBE_ERR_*`` code.

    Pure and side-effect free (the caller logs, and looks the message up).
    In ``PHASE_CONNECT`` exception TYPES are checked first — they are
    unambiguous there. In ``PHASE_SCHEMA`` the connection already
    succeeded, so type rules are skipped and only driver signatures apply.
    Signature matching classifies ONLY: the matched text never leaves this
    function.
    """
    if phase == PHASE_CONNECT:
        if isinstance(exc, ImportError):
            return C.PROBE_ERR_DRIVER_MISSING
        if isinstance(exc, ValueError):
            # Database.connect raises ValueError for an empty/unsupported DSN.
            return C.PROBE_ERR_BAD_DSN
    text = str(exc).lower()
    for candidate, signatures in C.PROBE_ERROR_SIGNATURES:
        if any(_matches(sig, text) for sig in signatures):
            return candidate
    return C.PROBE_ERR_UNKNOWN


def _host_of(dsn: str) -> Optional[str]:
    """The hostname of a URL-shaped DSN, or ``None`` when it has none.

    ``None`` means "this DSN carries no host", never "we failed to read
    one" — ``urlsplit`` raises on a malformed netloc (e.g. an unterminated
    IPv6 literal) and that exception is left to propagate, because
    conflating the two made an unparseable netloc look local and admitted.
    """
    return urlsplit(dsn).hostname


def _is_loopback_host(host: str) -> bool:
    """True when ``host`` is a loopback ADDRESS in any notation.

    The literal allowlist only holds the canonical spellings, so an IP such
    as ``127.0.0.2`` (all of 127/8 is loopback) or an expanded ``::1`` was
    refused even though it is local. ``ipaddress`` recognizes every form; a
    non-IP hostname (``localhost``) is not our concern here — the name
    allowlist handles it — so a parse failure just means "not a loopback IP".
    """
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _libpq_conninfo(dsn: str) -> Optional[dict]:
    """Parse ``dsn`` with libpq's OWN parser, or ``None`` when unavailable.

    The host allowlist is only meaningful if it constrains the host libpq
    will ACTUALLY dial, and libpq reads the URI query as connection keywords
    (``?host=`` overrides the authority, ``?hostaddr=`` sets the IP directly,
    ``?service=`` pulls the target from a file). Validating urlsplit's view
    while libpq connects by its own is a parser-differential (#101 follow-up),
    so where psycopg is importable we read the effective params from it.

    Returns the conninfo dict, ``{}`` if libpq rejected the DSN (no target to
    check — the later connect surfaces the error), or ``None`` if psycopg is
    absent (sqlite-only environments) so the caller uses the raw-query floor.
    """
    try:
        from psycopg.conninfo import conninfo_to_dict
    except Exception:  # noqa: BLE001 — psycopg optional; any import failure = absent
        return None
    try:
        return conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001 — malformed per libpq; no resolvable target
        return {}


def validate_probe_dsn(
    dsn: str, configured_dsns: Sequence[str] = ()
) -> Optional[str]:
    """Constrain what the probe will ATTEMPT (#101).

    Returns a ``constants.PROBE_ERR_*`` code to reject with, or ``None`` to
    proceed. This is the ONE place a DSN is admitted, so the empty case is
    classified here too rather than in a second check. Rejection happens
    BEFORE any connection, so this endpoint cannot be used to reach
    arbitrary hosts, nor — with ``SQLITE_MODE_RW`` at the open — to create
    files.

    ``configured_dsns`` are the operator's OWN DSNs (the saved config and
    whatever the server was started with — they differ after a config save,
    and both must stay testable). Their hosts are allowed alongside
    loopback, so "test the database I actually use" keeps working in either
    order. Pure apart from one existence check.
    """
    if not dsn:
        return C.PROBE_ERR_BAD_DSN

    # ONE parse for the whole policy — urlsplit raises on a malformed
    # netloc, so this single handler is what makes the function fail
    # CLOSED. Scheme is case-normalized: schemes are case-insensitive, so
    # `SQLITE://` must reach the SQLite rules rather than falling through
    # to the host branch.
    try:
        parts = urlsplit(dsn)
    except ValueError:
        return C.PROBE_ERR_HOST_NOT_ALLOWED
    scheme = parts.scheme.lower()
    if scheme not in C.PROBE_ALLOWED_SCHEMES:
        return C.PROBE_ERR_SCHEME_NOT_ALLOWED

    if scheme == C.SCHEME_SQLITE:
        # Scheme says sqlite, so the `sqlite://` form is required — a
        # single-slash `sqlite:/path` is not one we can resolve, and must
        # not fall through to the host branch and be admitted.
        if not is_sqlite_dsn(dsn):
            return C.PROBE_ERR_SCHEME_NOT_ALLOWED
        target = sqlite_target(dsn)
        if target == SQLITE_MEMORY:
            return None  # touches no filesystem path at all
        # Existing FILE only. The open itself enforces this (SQLITE_MODE_RW);
        # checking here just makes the failure specific and actionable.
        if not os.path.isfile(target):
            return C.PROBE_ERR_SQLITE_FILE_MISSING
        return None

    # We validate parts.hostname, but psycopg/libpq re-parses the RAW dsn —
    # a different URI parser. Close that gap before trusting the host:
    #   - a URL fragment has no meaning to libpq, so a `#` means the
    #     authority we checked is not the whole authority libpq will read
    #     (`…@localhost#@evil.example` parses to host=localhost here while
    #     the real target hides in the fragment);
    #   - an authority whose port will not cast (`localhost:5432:9999`)
    #     likewise is not the clean host:port we validated.
    # Either way we cannot vouch for the host, so refuse.
    if parts.fragment:
        return C.PROBE_ERR_HOST_NOT_ALLOWED
    try:
        _ = parts.port
    except ValueError:
        return C.PROBE_ERR_HOST_NOT_ALLOWED

    allowed = set(C.PROBE_LOOPBACK_HOSTS)
    for configured in configured_dsns:
        if not configured:
            continue
        try:
            configured_host = _host_of(configured)
        except ValueError:
            continue  # unparseable: contributes nothing, refuses nothing
        if configured_host:
            allowed.add(configured_host)

    def _host_ok(h: Optional[str]) -> bool:
        # A hostless target is local by nature (unix socket); otherwise it
        # must be an allowlisted name or a loopback address in any notation.
        return h is None or h in allowed or _is_loopback_host(h)

    # Validate the host libpq will ACTUALLY contact, read from the SAME
    # parser that connects. This closes the query-keyword redirect class
    # (?host=, ?hostaddr=, ?service=) at its root rather than by spelling.
    info = _libpq_conninfo(dsn)
    if info is None:
        # No libpq parser here — inspect the raw query and refuse any keyword
        # that would redirect the target out from under the allowlist.
        query_keys = {k.lower() for k, _ in parse_qsl(parts.query, keep_blank_values=True)}
        if query_keys & set(C.PROBE_DSN_REDIRECT_PARAMS):
            return C.PROBE_ERR_HOST_NOT_ALLOWED
    else:
        # ?service= pulls the host from a file we cannot inspect — refuse.
        if info.get("service"):
            return C.PROBE_ERR_HOST_NOT_ALLOWED
        # Both the name (host) and the direct IP (hostaddr) are dialled, so
        # every one that is set must be permitted.
        for key in ("host", "hostaddr"):
            target = info.get(key)
            if target and not _host_ok(target):
                return C.PROBE_ERR_HOST_NOT_ALLOWED

    # `parts` came from the guarded urlsplit above, so reading the host off
    # it cannot raise here. This is the authority-host check: the primary
    # gate without libpq, a redundant floor with it.
    if _host_ok(parts.hostname):
        return None
    return C.PROBE_ERR_HOST_NOT_ALLOWED


def _error_payload(code: str) -> dict[str, Any]:
    """The ONE place a failure response is shaped, and the ONE place a code
    is turned into text — so every failure path stays identical."""
    return {"ok": False, "error_code": code, "error": C.PROBE_ERROR_MESSAGES[code]}


def _failure(exc: Exception, *, phase: str) -> dict[str, Any]:
    """Log the full exception; return a payload built ONLY from constants."""
    _log.warning("test-connection probe failed (%s phase)", phase, exc_info=exc)
    return _error_payload(classify_probe_error(exc, phase=phase))


class ReadOnlyUnavailable(RuntimeError):
    """PostgreSQL could not be put into a verified read-only state."""


def _enforce_read_only(db: Database) -> None:
    """Make writes impossible before ANY probe query runs — or refuse.

    SQLite is already read-only at the file handle (``SQLITE_MODE_RO``).
    PostgreSQL has no open-time mode, so the session is set read-only and
    then VERIFIED, and the probe REFUSES if that state cannot be
    established.

    Two details that make the naive version wrong:

    - ``SET TRANSACTION READ ONLY`` applies to the CURRENT transaction and
      does nothing if none is open, so the SESSION default is set instead
      and any implicit transaction is ended first so the new default
      actually governs what follows.
    - TWO transaction boundaries are required, not one. Under psycopg's
      default (non-autocommit) behaviour the ``SET`` itself opens a
      transaction, and that transaction began under the OLD default — so
      verifying inside it reads the mode of the transaction in flight
      rather than the default just established. The SET is committed
      before the check, so the verification runs in a NEW transaction
      that actually inherits it.
    - swallowing the failure would make the real invariant "read-only if
      it happens to work". The whole point of the database-level guard is
      that a future accidental write is impossible; failing open leaves it
      possible on exactly the connections where the guard did not take.
    """
    if db.dialect != DIALECT_POSTGRES:
        return
    try:
        db.rollback()  # end any implicit transaction, so the new default applies
        db.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        db.commit()    # end the SET's OWN transaction, or the check below
                       # observes that transaction instead of the new default
        row = db.query_one("SELECT current_setting('transaction_read_only')")
    except Exception as exc:  # noqa: BLE001
        raise ReadOnlyUnavailable("could not set a read-only session") from exc
    value = str(row[0]).lower() if row else ""
    if value not in ("on", "true"):
        raise ReadOnlyUnavailable(f"read-only session not in effect (got {value!r})")


def _cct_schema_present(db: Database) -> bool:
    """Is the CCT store initialized HERE — under the same name resolution
    the counting query will use?

    Two things this must not do:

    - **Resolve differently from the query it guards.** An
      ``information_schema.tables`` lookup with no ``table_schema`` filter
      matches any accessible schema, while ``SELECT ... FROM
      copilot_session`` resolves through ``search_path``. A relation in
      some other schema would then report the store as present while the
      count referred to nothing, or to a different table. ``to_regclass``
      uses the same search-path resolution as the query.
    - **Turn a permission error into "absent."**
      ``information_schema.tables`` only lists tables the caller has some
      privilege on, so a real CCT store the probe user cannot read would
      have been reported as an uninitialized database and the operator
      told to run setup. Nothing here catches a privilege failure: an
      unreadable table surfaces from the COUNT as a genuine schema-phase
      error.

    Both CCT marker tables are required, so a database that merely happens
    to contain something named ``copilot_session`` is not mistaken for an
    analytics store.
    """
    if db.dialect == DIALECT_SQLITE:
        row = db.query_one(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type='table' AND name IN ('copilot_session', 'schema_version')"
        )
        return bool(row) and int(row[0]) == 2
    row = db.query_one(
        "SELECT to_regclass('copilot_session'), to_regclass('schema_version')"
    )
    return bool(row) and row[0] is not None and row[1] is not None


def probe(dsn: str, configured_dsns: Sequence[str] = ()) -> dict[str, Any]:
    """Test a DSN. ``configured_dsns`` are the operator's own DSNs, kept
    SEPARATE from the caller-supplied one so policy can tell them apart
    (#101) — a caller-supplied host is only allowed if it is loopback or
    matches one of the configured ones."""
    # Constrain what we will attempt BEFORE attempting anything (the empty
    # DSN is classified in there too, so there is ONE admission decision).
    rejection = validate_probe_dsn(dsn, configured_dsns)
    if rejection is not None:
        return _error_payload(rejection)
    # The effective target (the caller's DSN, else the startup/first-run
    # DSN) is checked against the old home before it is opened (#594).
    from ..config import ConfigError, refuse_old_store

    try:
        refuse_old_store(dsn)
    except ConfigError as exc:
        _log.warning("test-connection probe refused: %s", exc)
        return _error_payload(C.PROBE_ERR_LEGACY_HOME)
    try:
        # SQLITE_MODE_RO: a connection TEST must never modify the target.
        # `rw` refuses to CREATE but still permits writes to an existing
        # file, and the probe used to run apply_ddl — so testing a DSN
        # against somebody else's database silently added the CCT schema
        # to it. Read-only is enforced at the OPEN, so no code path below
        # can write even by mistake.
        db = Database.connect(dsn, sqlite_mode=SQLITE_MODE_RO)
    except Exception as exc:  # noqa: BLE001 — report any connect failure
        return _failure(exc, phase=PHASE_CONNECT)
    try:
        # BEFORE any query: refuse rather than probe a target we cannot
        # guarantee we are unable to modify.
        _enforce_read_only(db)
        present = _cct_schema_present(db)
        sessions = None
        if present:
            row = db.query_one("SELECT COUNT(*) FROM copilot_session")
            sessions = int(row[0]) if row else 0
        # `schema_present` is reported rather than acted on. Creating the
        # schema is SETUP's job; doing it here made a read-only-sounding
        # operation mutate a caller-named database. `sessions` is null when
        # there is no schema to count — never 0, which would read as an
        # empty CCT store.
        return {
            "ok": True,
            "dialect": db.dialect,
            "schema_present": present,
            "sessions": sessions,
        }
    except ReadOnlyUnavailable as exc:
        _log.warning("test-connection probe refused: %s", exc)
        return _error_payload(C.PROBE_ERR_READ_ONLY_UNAVAILABLE)
    except Exception as exc:  # noqa: BLE001
        return _failure(exc, phase=PHASE_SCHEMA)
    finally:
        db.close()
