# benchmarks.adapters.saas_delivery.seal — the evaluator's files, sealed (FR-8).
#
# One encrypted archive per task holds the checks, the reference and the wrong
# solutions. A readable copy exists only while tasks are written, validated or
# graded, and no attempt starts beside one. The passphrase goes to openssl
# through a pipe: never an argument, a file or a log line.

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path

ARCHIVE_SUFFIX = ".tar.enc"
_CIPHER = ("-aes-256-cbc", "-pbkdf2", "-iter", "600000", "-md", "sha256")


class SealError(RuntimeError):
    """The archive could not be written or read, or is not the one expected."""


@dataclass(frozen=True)
class Evaluator:
    """The operator's private settings: where the evaluator's files are.

    ``unsealed`` is the only place grading writes a readable copy to.
    ``readable_copies`` are the other places one may be in (the authoring
    directory). ``terms`` and ``source_repositories`` are for the transcript
    search.
    """

    archives: Path
    unsealed: Path
    readable_copies: tuple[Path, ...] = ()
    terms: tuple[dict, ...] = ()
    source_repositories: tuple[str, ...] = ()

    def archive(self, task_id: str) -> Path:
        return self.archives / f"{task_id}{ARCHIVE_SUFFIX}"

    def readable(self) -> list[Path]:
        """The readable copies that exist now."""
        return [path for path in (self.unsealed, *self.readable_copies) if os.path.lexists(path)]


def load_evaluator(path: Path) -> Evaluator:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Evaluator(
        archives=Path(raw["archives"]).expanduser(),
        unsealed=Path(raw["unsealed"]).expanduser(),
        readable_copies=tuple(Path(item).expanduser() for item in raw["readable_copies"]),
        terms=tuple(raw["terms"]),
        source_repositories=tuple(raw["source_repositories"]),
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def directory_sha256(folder: Path) -> str:
    """One hash over the paths and contents of a directory's files."""
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    lines = [f"{sha256_file(path)}  {path.relative_to(folder).as_posix()}\n" for path in files]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def seal(source: Path, archive: Path, passphrase: str) -> str:
    """Encrypt the directory ``source`` into ``archive``; return its SHA-256."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        tar.add(source, arcname=".")
    sealed = _openssl(["-e", "-salt"], data.getvalue(), passphrase)
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(sealed)
    return hashlib.sha256(sealed).hexdigest()


def unseal(archive: Path, expected_sha256: str, target: Path, passphrase: str) -> None:
    """Decrypt ``archive`` into ``target``, if it is the archive that was fixed."""
    sealed = archive.read_bytes()
    if hashlib.sha256(sealed).hexdigest() != expected_sha256:
        raise SealError(f"{archive} is not the archive of the manifest")
    data = _openssl(["-d"], sealed, passphrase)
    target.mkdir(parents=True)
    # The archive's hash was checked, so its members are the author's own.
    # Python 3.10 and 3.11 have the safe filter only in later patch versions.
    options = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(target, **options)
    except tarfile.TarError as exc:
        raise SealError(f"{archive}: wrong passphrase or damaged archive") from exc


def _openssl(mode: list[str], data: bytes, passphrase: str) -> bytes:
    if not passphrase or "\n" in passphrase:
        raise SealError("the passphrase must be one line and not empty")
    read_end, write_end = os.pipe()
    try:
        with os.fdopen(write_end, "wb") as pipe:
            pipe.write(passphrase.encode() + b"\n")
        done = subprocess.run(
            ["openssl", "enc", *mode, *_CIPHER, "-pass", f"fd:{read_end}"],
            input=data, capture_output=True, pass_fds=(read_end,), check=False,
        )
    except OSError as exc:
        raise SealError(f"openssl could not be run: {exc}") from exc
    finally:
        os.close(read_end)
    if done.returncode != 0:
        raise SealError(f"openssl failed (wrong passphrase or damaged archive): exit {done.returncode}")
    return done.stdout
