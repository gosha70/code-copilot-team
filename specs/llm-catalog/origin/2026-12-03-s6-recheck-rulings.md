# S6 rulings — Nosherwan's re-check of #560, and the review of 62a29c4

The owner's rulings of 2026-12-03 on what Nosherwan's re-check of #560 (at
`ee52d51`, 2026-12-02) left open, and on a finding of the review of
`62a29c4` (2026-12-03). The re-check's first item, a launch window that
ended on the next launch's second, was fixed in `e966900`; these rulings
cover the rest.

What the choices rested on:

- **Late starts.** Codex's interactive mode writes a session's file at its
  first message, so with two interactive launches of one target in one
  project, a session whose first message comes after the second launch
  falls in that launch's window: reproduced at `62a29c4`, launches at :10
  and :20 and sessions starting at :25 and :30 left no session claimed. No
  time window can tell idle sessions apart.
- **A per-launch provider id.** Run against codex-cli 0.147.0 behind a
  local stub, a throwaway `HOME` and `CODEX_HOME`: Codex records the
  overlay's provider id in the session file's first record, a launch's own
  `cct-<binding>-<launch id>` included, for `exec` and for the TUI; a
  resume works with that id and with `cct-<binding>`, and leaves the
  recorded id as it was.
- **A plain resume.** With no overlay, Codex resumes a session on its own
  default provider and model, whatever provider the session recorded
  (`verification/codex-capture.md`, section 5): `api.openai.com` there.
- **A managed `requirements.toml`.** codex-cli 0.147.0 reads
  `/etc/codex/requirements.toml`; its binary names the keys
  `allow_managed_hooks_only` and `feature_requirements`. Not exercised: it
  is a root-owned system file.

## The rulings

1. **Match by a per-launch provider id.** A launch that starts a session
   names its provider `cct-<binding>-<launch id>`, and its stamp records
   that id; the session Codex records under it is the launch's, whenever its
   first message comes. Time windows remain only for launches stamped
   before this, whose sessions record `cct-<binding>`. Kiro, which records
   nothing a launch can choose, keeps its windows, and its guide states the
   limit.
2. **Refuse a plain resume of a session started on a catalog target that
   has no stamp.** `codex-code resume <id>`, without `--llm`, of a session
   whose file names a `cct-` provider and which has no stamp, is refused
   before Codex runs, naming that provider and the way on: fork it onto its
   target with `codex-code --llm <target> fork <id>`.
3. **Leave stuck stamps.** A launch that never gets a session keeps its
   stamp; #565 tracks settling launches.
4. **Document the managed hooks.** The guide says that a managed
   `requirements.toml` can keep the probe's guard off, and that the test
   then cannot pass.

## Rulings of 2026-12-04, on the review of `ed86e29`

The review confirmed the late-start fix and found that the matcher still
claimed only a launch's one candidate and then removed the launch's stamp,
so a second conversation inside one interactive Codex session, recorded
under the same launch's provider id, was never stamped. It also noted that
the refusal of ruling 2 covers any provider id that starts with `cct-`,
one a user defined themselves included. Run on codex-cli 0.147.0 behind a
local stub (`verification/codex-provider-id-capture.md`): a fork's file
records the fork launch's own provider id, not its source's, so the
refusal's way on, a fork onto the target, is matched to that fork.

5. **Every session recorded under a launch's own provider id is that
   launch's.** Each one gets the launch's stamp, its fork link read from
   the session's own record. An interactive launch's stamp stays, so later
   conversations are claimed too; an `exec` launch, which runs one session,
   is settled at its claim. A launch that has claimed a session is no
   longer listed as unmatched. Ruling 1 reads so; the one-candidate rule
   stays for launches stamped before, matched by time.
6. **The refusal keeps covering every `cct-` id, with advice the user can
   follow.** When no catalog binding matches the id, the refusal also says
   that a provider of the user's own is resumed with plain
   `codex resume <id>`.
