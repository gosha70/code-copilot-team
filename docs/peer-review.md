# Peer Review (Multi-Copilot)

How a second model reviews your work: the round, the verdict contract, the findings file, the fallback chain, and every switch that turns it on. The ordered setup for a specific reviewer is the [auto code review cookbook](auto-code-review-setup.md).

Code Copilot Team supports **dual-copilot peer review** — a second AI provider automatically reviews your work at phase completion. This catches blind spots that a single provider misses, using the same structured collaboration protocol regardless of which providers are involved.

📖 **Ordered setup, verified on real runs:** [docs/auto-code-review-setup.md](auto-code-review-setup.md) — choosing a reviewer (a hosted API such as DeepSeek, a local model such as the DGX Spark, or a CLI), the provider entry, the probe that proves it answers, enabling it per session and per unattended run, cost, the diff limit, and where the result lands. Also served in the Studio's Guides tab.

### Prerequisites

1. **Install Code Copilot Team** — run `./scripts/setup.sh --claude-code` (see [Quick Start](../README.md#quick-start)). This installs the peer review components, in two groups:
   What the automatic flow uses:
   - `peer-review-on-stop.sh` hook to `~/.claude/hooks/`
   - `/phase-complete` command to `~/.claude/commands/`
   - Provider profile seed to `~/.cct/providers.toml`

   > **Upgrading?** `./scripts/setup.sh --sync --claude-code` refreshes
   > templates, the launcher and the `cct` shim, but does **not** reinstall
   > `peer-review-runner.sh`, `providers-health.sh` or `lib/` in
   > `~/.local/bin`. If you installed before `lib/review-verdict.sh` shipped,
   > the runner there will still refuse to start; run the full install again.
   > If you installed before 2.1, also run `cct home migrate --dry-run`, then
   > `cct home migrate` ([docs/cct-home.md](cct-home.md)).
   >
   > A full `./scripts/setup.sh --claude-code` run installs the pair, and is
   > safe to re-run over an existing install: your provider profile,
   > `~/.claude/CLAUDE.md` and `~/.claude/settings.json` are preserved — the
   > installer skips files it has already placed. The exception is the
   > **hooks**, which are managed files and get replaced; if you have edited
   > one, save it first.
   >
   > If you would rather change nothing else, copy the one missing file:
   >
   > ```bash
   > mkdir -p ~/.local/bin/lib
   > cp scripts/lib/review-verdict.sh ~/.local/bin/lib/
   > ```

   Installed for use by hand, not called by the flow:
   - `providers-health.sh` to `~/.local/bin/`
   - `peer-review-runner.sh` to `~/.local/bin/`, with its verdict parser at
     `~/.local/bin/lib/review-verdict.sh` — the runner sources that file at
     startup and refuses to run without it.

   > **`peer-review-runner.sh` reviews one marker you write yourself.**
   > Nothing in the product calls it: the review a session runs is driven by
   > `/review-submit`, which uses `scripts/review-round-runner.sh` from a
   > checkout. The runner takes the path to a JSON marker and reads six
   > fields — `feature_id`, `phase`, `target_ref` and `subject_provider` are
   > required; `peer_provider` falls back to the profile default and
   > `review_scope` to `both`:
   >
   > **The marker's location is part of the contract**: it must be at
   > `<repo>/.cct/review/<name>.json`, because the runner derives the project
   > directory from that path by going three levels up — that is the
   > repository it reviews and under which it writes the artifact. A marker
   > anywhere else is refused before anything runs. Create the directory
   > first; nothing creates it for you:
   >
   > ```bash
   > cd /path/to/your/repo
   > mkdir -p .cct/review
   > cat > .cct/review/pending.json <<'JSON'
   > {
   >   "feature_id": "my-feature",
   >   "phase": "build",
   >   "target_ref": "HEAD",
   >   "subject_provider": "claude",
   >   "subject_model": "mock-builder-model",
   >   "subject_model_status": "reported",
   >   "peer_provider": "deepseek",
   >   "review_scope": "both"
   > }
   > JSON
   > ~/.local/bin/peer-review-runner.sh .cct/review/pending.json
   > ```
   >
   > The marker also carries `subject_model` and `subject_model_status`
   > (`reported` or `unverified`) for model independence (#667); a marker that
   > names a Claude `session_id` has its builder model read from that session's
   > transcript instead. The runner refuses a reviewer whose reported model
   > equals the builder's (model identity, not spelling: case, `[1m]`-style
   > suffixes, provider prefixes and date suffixes are normalised), or whose
   > model cannot be established: a configured profile model or a CLI that
   > reports none counts as `unverified` after the review. Unless
   > `specs/<feature_id>/automation.json` declares
   > `review.allow_same_model: {"reason": "..."}` — never allowed for an R3
   > phase, or when the phase's task group cannot be mapped (pass `phase_num`
   > in the marker; a config `phases` override refuses the exception). The
   > artifact records both models, the independence result, and any exception
   > reason. The same check runs in `review-round-runner.sh` for
   > `/review-submit`.
   >
   > `target_ref` is the ref the review diffs against, so point it at a
   > commit with real changes — `HEAD~1`, a branch point, a tag. The provider
   > is executed with that repository as its working directory, so a provider
   > command that reads the checkout reads *that* one no matter where you ran
   > the runner from. It writes the artifact under
   > `<repo>/specs/<feature_id>/collaboration/`, prints the verdict, and
   > DELETES the marker once it has accepted it — on success and on a failure
   > it reports. The one exception is a marker in the wrong place: that is
   > refused before the marker is consumed, so you only have to move it.
   >
   > Expect `PASS` or `FAIL`. **`INCONCLUSIVE` with zero blocking findings**
   > has three common causes, and only the first two are the reviewer
   > answering correctly:
   >
   > - a `feature_id` with no `specs/<id>/` artifacts;
   > - a `target_ref` that produces an empty diff;
   > - a provider whose output the verdict parser could not read — a CLI that
   >   printed an error, or a model that answered without the verdict line.
   >
   > Read the artifact under `specs/<feature_id>/collaboration/` to tell them
   > apart: the first two say so in the summary.

2. **Install the peer provider CLI** — the peer provider must be available on your machine. For example, to use OpenAI Codex as a peer reviewer, install the Codex CLI first.

3. **Verify provider availability:**
   ```bash
   providers-health.sh
   ```

### Setup — New Projects

```bash
# 1. Init project from template
cct init ml-rag ~/projects/my-app

# 2. Start session with peer review
cct start --peer-review codex ~/projects/my-app
```

### Setup — Existing Projects

No project-level changes required. Peer review is driven entirely by session flags and global hooks:

```bash
# Just add --peer-review to your usual launch command
cct start --peer-review codex ~/projects/existing-app

# Or use the default peer from your provider profile
cd ~/projects/existing-app && cct start --peer-review
```

### How It Works

1. **Start a session with peer review enabled:**
   ```bash
   cct start --peer-review codex ~/projects/my-app     # explicit peer provider
   cct start --peer-review ~/projects/my-app            # default peer from profile
   cct start --peer-review-off ~/projects/my-app        # disable for this session
   cct start --peer-review-scope code ~/projects/my-app    # scope: code|design|both
   ```

2. **Work normally** through the Plan → Build phases. Claude detects `CCT_PEER_REVIEW_ENABLED=true` in the environment and sets `collaboration_mode: dual` in the SDD plan.

3. **Run `/review-submit`** after completing work — the Build agent runs this to start the review loop. The runner spawns a reviewer LLM in a read-only sandbox, captures structured findings, and returns a verdict. On FAIL, the agent addresses findings and resubmits. On PASS, proceed to `/phase-complete`.

4. **Run `/phase-complete`** when review passes — validates that `loop-summary.json` exists, runs the post-phase checklist, and presents the commit for approval.

5. **Review the artifact** — the collaboration artifact (`build-review.md` or `plan-consult.md`) is written to `specs/<feature-id>/collaboration/` with structured findings and a verdict.

### Provider Profile

Peer providers are configured in `~/.cct/providers.toml` (seeded by setup):

```toml
[defaults]
peer_for.claude = "codex"
peer_for.codex = "claude"

[providers.codex]
type = "cli"
# Flags verified by executing codex-cli 0.147.0; see
# specs/codex-provider-command/verification/codex-reviewer-capture.md.
# `2>/dev/null` is required: codex echoes the prompt to stderr and the runner
# captures providers with `2>&1`, which made a FAIL parse as PASS.
command = "codex exec --color never -s read-only --skip-git-repo-check - < {review_request} 2>/dev/null"
timeout_sec = 300
healthcheck = "codex --version"

[providers.ollama]
type = "ollama"
command = "ollama run {model} < {review_request}"
model = "llama3"
timeout_sec = 600
healthcheck = "ollama list"
```

Every provider currently requires a `command` template with `{review_request}` and `{model}` placeholders. The `type` field (`cli`, `openai-compatible`, `ollama`, `custom`) declares the provider topology and will enable type-aware dispatch and dedicated adapter scripts in a future update. See `shared/templates/provider-profile-template.toml` for all type-specific fields and commented-out examples.

### Safety Model

- **Fail-closed** — enforced at two levels: (1) `/phase-complete` requires `loop-summary.json` with PASS or bypass before proceeding, (2) the stop hook blocks session end if review was started but not completed (exit 2). If review was never started, the hook warns but does not block.
- **Circuit breakers** — max rounds (default 5), wall-clock timeout (15 min), stale findings, provider unavailability. All escalate to human via `/review-decide`.
- **Read-only sandbox** — reviewer runs in a snapshot copy; real working tree is never modified by the reviewer.
- **Escape hatch** — set `CCT_PEER_BYPASS=true` to skip validation. CI rejects bypass artifacts.
- **Test claims are run** — a blocking finding that says a test fails is checked by running that test first; if it passes, the finding is marked `test_claim.disputed` and does not block, and a FAIL resting only on disputed claims becomes PASS (`verdict_override: disputed_test_claims`). A Python test is run with the project's own virtual environment when it has pytest. A test that could not be run is recorded as `test_claim.outcome: inconclusive`, not as a failure; the finding still blocks. `CCT_REVIEW_CHECK_TEST_CLAIMS=false` turns this off; `CCT_REVIEW_CLAIM_TIMEOUT_SEC` (default 120) bounds each run. See the [`review-loop`](../shared/skills/review-loop/SKILL.md) skill (#406).
- **Identity tracking** — collaboration artifacts include `peer_profile` (provider name) and `runner_fingerprint` (SHA-256 of provider config) for auditability.

### Collaboration Modes

| Mode | When | What Happens |
|---|---|---|
| **single** (default) | No `--peer-review` flag | Standard single-provider workflow, no peer review |
| **dual** | `--peer-review [provider]` | Peer reviews at `/phase-complete`, artifacts written to `specs/` |

### Independent Reviewer Setup (Codex)

Complementary to the runner loop above: configure a copilot as the project's
**independent senior reviewer** through its own instruction-file mechanism —
persistent review rules that apply to every `/review`, `codex review`, or
GitHub `@codex review` session, with no runner involved.

The reviewer must classify each change as `on-target`, `overcomplicated`, or
`off-target` against the originating request. Passing tests cannot substitute
for that scope check, and every review includes an explicit simplification pass.

```bash
# Install for a project (Codex first; the dispatch table takes future tools)
./scripts/setup-reviewer.sh --codex /path/to/project

# Then fill in the project-owned configuration and start a fresh session
$EDITOR /path/to/project/docs/CODE_REVIEW_PROJECT.md
```

What it installs, and who owns what:

| File | Ownership | On re-run |
|---|---|---|
| `docs/CODE_REVIEW.md` | Managed (marker header) | Refreshed from `shared/review/` |
| `docs/CODE_REVIEW_PROJECT.md` | **Project-owned** | Never overwritten; uninstall keeps it once customized |
| `AGENTS.md` loader block | Managed (marker-guarded) | Refreshed in place; content outside markers untouched |

The review rules enforce a read-only boundary, complete-diff scope, SDD/origin
gating, evidence-backed findings (P0–P3), and `PASS`/`FAIL`/`INCONCLUSIVE`
verdicts — never `PASS` because another agent said tests passed. CCT-generated
`AGENTS.md` files get the loader at the generator layer (`generate.sh`), so
regeneration preserves it; a stale generated file without the loader makes the
installer fail loudly (exit 65) rather than report an inert setup as success.
Spec: `specs/copilot-reviewer-setup/`.
