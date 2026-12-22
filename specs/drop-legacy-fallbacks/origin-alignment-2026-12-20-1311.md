# Origin alignment check — drop-legacy-fallbacks

Checked 2026-12-20, after implementation.

Origin: issue #594, and the owner's choices of 2026-12-20: release 2.3.0, and
the spec that stops a command on an unmigrated entry.

Origin claim:
> Stop reading ~/.code-copilot-team and a Pi project's .code-copilot-team/
> files. A file left there reads as not found, with a message naming the
> migrate command. Doctor, `cct home` and setup keep naming what is left.
> Tests, docs and an upgrade note follow.

Working claim:
> The change does that, and stops instead of "not found", as approved. Two
> details beyond the approved plan are recorded in it: the check takes the
> resolved path, and Session Analytics also stops on a store or graph path
> inside the old home, which setup before 2.1 wrote into .env.

Verdict: aligned
Confidence: high
