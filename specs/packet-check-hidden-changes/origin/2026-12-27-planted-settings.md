# Addition to packet-check-hidden-changes (2026-12-27), after the build

From the external reviewer's text, pasted by the owner as the answer to the orchestrator's question "Should I add the planted-settings check to this PR":
- Before a delegated or reconciling session starts, record the repository's git settings and hooks; compare after it ends; refuse and report a difference.
- Cover every place: the shared configuration file, the per-worktree configuration files (all worktrees), the hooks directory (also one named by core.hooksPath inside the repository), files the configuration includes (conditional includes too, recursively), and info/attributes and info/exclude of the shared directory. A check of the main file alone gives false confidence.
- The refusal says plainly that nothing was undone, that the setting is still there, and which file to inspect before running any other git command in that repository.
- Accepted cost: a change by the owner or another session during the task refuses it too; one rerun.
- Reading the settings must run nothing the session planted.
Also: a clear refusal at the start when git is older than 2.29, with a test.
