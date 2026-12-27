# LLM Routing

Routing an auto-build task to a backend by route class and role, under an execution profile. Read-only commands first (validate, status, explain), then the ones that change state.

Policy-driven tiered LLM routing — continuing a build on another
provider when the preferred one is unavailable — arrives in increments
(#109). **Increment A routes and executes NOTHING**: it ships the
validated configuration surface, the normalized failure contract, and
read-only inspection commands that later increments act on. With no
routing registry configured, existing build and execution behavior is
unchanged.

- **The registry** (`~/.cct/routing.toml`, template at
  `shared/templates/routing/routing.toml.example`) declares execution
  profiles — each a validated combination of backend (`claude-code`,
  `codex`, `pi`), provider, model, capability tier (CLOSED vocabulary:
  `tier1 | tier2`), priority, quota pool (profiles sharing one
  subscription share one exhaustion domain), roles, tool profile, and
  data policy — plus route classes (`tier_order`). The file is a
  CONSTRAINED TOML dialect: only the subset CCT implements is
  accepted; unsupported constructs are rejected by name, never
  approximated. Credentials are REFERENCES (a backend login mode or an
  environment-variable name) — a literal secret anywhere in the file
  is refused, and no routing command ever reads the referenced value.
  `[policy]` accepts only behavior an owning increment enforces.
  Increment D promotes `failback`, `healthy_probes_required`, and
  `minimum_profile_dwell_sec`; `max_switches_per_task` remains refused
  because nothing implements it.
- **Repositories restrict, never grant.** `automation.json` may carry
  a `routing` block that can ONLY narrow the operator's registry —
  disable routing, restrict `allowed_profiles`, pick a default route
  class. Profile definitions, credential/endpoint/identity/capability
  fields are refused by name. Only two behavior-bearing sub-blocks
  have been promoted, both restriction-only: `tier2.delegation_enabled`
  (#254 C) and `recovery.{wake_enabled,auto_failback_enabled}` (#257 D);
  any other key inside them is refused. The effective policy is the most-restrictive combination, and
  the merge proves `effective ⊆ user-registry` over complete
  executable identities — a repo cannot keep a profile id while
  changing what it executes as.
- **The normalized failure contract**
  (`shared/schemas/routing-result.schema.json`) classifies backend
  failures by CAUSE — `quota_exhausted` (shared allowance spent,
  hours-scale) is not `rate_limited` (short throttle); `auth` and
  `invalid_request` never read as "try another profile"; `denied`
  requires an affirmative policy signal and is never rerouted around;
  ordinary build/test failures are `execution`, not provider events;
  anything unmatched is `unknown` and FAILS CLOSED. Increment B owns
  what each cause does; an HTTP status alone never determines cause.
> Commands on this page are written `./scripts/cct …`, to be run from the
> repository root. `setup.sh --claude-code` installs a `cct` shim in
> `~/.local/bin`, so the bare `cct …` spelling used by the tool's own `--help`
> works once that directory is on `PATH`.

- **Inspection commands** (read-only; no probe, no network, no state
  writes): `./scripts/cct routing validate` (registry + repo restrictions +
  merge), `./scripts/cct routing status` (per-profile rows; every profile is
  `unknown` until runtime records state — unknown is never treated as
  healthy; D also renders each next-probe instant and refuses a corrupt
  existing state store instead of displaying it as empty. Credential columns report presence only, where
  `set` means a NON-EMPTY value is present behind the referenced
  variable — never the value itself), and `./scripts/cct routing explain
  --route-class <class>` (a pure configuration-resolution dry run
  that states it is not an availability decision).

### Profiles that name an LLM catalog target (#400)

A profile can name a target from the [LLM catalog](llm-catalog.md) instead of repeating its provider, model, endpoint and credential:

```toml
[[profiles]]
id = "deepseek-routed"
llm = "deepseek"
binding = "deepseek-claude"
capability_tier = "tier1"
priority = 15
quota_pool = "deepseek-api"
roles = ["build"]
tool_profile = "deepseek-compatible"
```

`backend` is the binding's harness, and `provider`, `model`, `protocol`, the endpoint (`base_url` or `base_url_env`), the credential (`credential_env` or `credential_mode`) and `data_policy` come from the catalog: the llm's provider and model, the binding's endpoint, and the provider's credential and `data_policy`. Writing one of them beside `llm` is refused as a conflict. `binding` is required beside `llm`, and must be one of that llm's bindings on `claude-code`, `codex` or `pi`: routing does not launch Kiro. The catalog's provider must declare a `data_policy` (`approved-cloud` or `local-only`). A registry with no such profile needs no catalog. While one profile names an llm, though, the registry is valid only with a valid catalog: a missing or invalid catalog stops routing for every profile, ordinary ones included, until the catalog is fixed or that profile is removed.

Such a profile is selected only when its target has passed its test (`./scripts/cct llm test <target> --harness <harness>`) and the worktree's [allow-list](llm-catalog.md#a-projects-allow-list), where it has one, names the target: an untested, incompatible or disallowed target is skipped like an unavailable profile, and the selection's reason says why. The supervisor checks this before every selection, against the catalog as it is then, so within one run a target tested meanwhile becomes eligible, and one whose test no longer stands (after `cct llm edit` changed its model, say) is skipped from then on. A catalog that becomes invalid during a run refuses every such profile until it is valid again, while the other profiles keep routing. A profile whose catalog entry changes a field the run records for it (its harness, provider, model, endpoint, credential or `data_policy`) is not selected again in that run, which keeps the record it started with; the next run takes the edit. An edit outside those fields (an endpoint's auth header, say) needs only a passing test, and the launch identity journaled follows it. It launches through the launcher's `--llm <llm>@<binding>`, with `claude-code -p`, `codex-code exec` (instead of the raw `codex` binary) and `pi-code -p`, which resolves, gates and stamps the session as any `--llm` launch does; the supervisor wires no endpoint or credential itself. The journal's `routing_launch_env` line and the attempt's started record carry the target and the launch-identity digest, which the session's stamp records too, and the credential the child reads is scrubbed from its captured output. `./scripts/cct routing status` marks such a profile `(--llm <target>)`. `./scripts/cct routing explain` names the target an eligible one launches with, and rejects one whose target has not passed its test, in the selection's words; it reads no worktree's allow-list, which selection applies in the worktree it runs in. The routing probe runs it with `--llm` as well, scrubs the target's credential from what the child prints, and removes the stamp the launcher writes for the probe's throwaway session. A codex target is not probed there, because the probe runs claude-code or pi: its probe is unverifiable before any spend, which leaves the profile `unknown`, as any unverifiable probe does, and `cct llm test` tests it.

### Tier-1 failover (#109 increment B)

Increment B makes the foundation act. The cooldown supervisor gains an
EXPLICIT opt-in routing mode:

```bash
scripts/cooldown-supervisor.sh <feature> --routing --profile unattended
```

Without `--routing`, supervisor behavior is unchanged — configuration
existing is never activation. With it, every failed attempt is
classified through the frozen nine-cause taxonomy and acted on by a
total normative table:

- **`quota_exhausted` cools the WHOLE quota pool** to the provider's
  reset time (profiles sharing a subscription share the exhaustion —
  the router never wastes an attempt on a sibling of a spent pool);
  a bounded fallback cooldown applies when reset evidence is absent.
- **`rate_limited` retries the SAME profile exactly once**
  (Retry-After honored) before failing over; `auth` disables exactly
  that profile and B never re-enables it automatically — time-based
  decay applies only to cooldowns, and increment D owns disabled-state
  recovery; request-local incompatibilities never poison a
  profile for future work; `denied` and `unknown` fail closed —
  never rerouted around; ordinary build/test failures follow the
  existing breaker path, never provider health.
- **Selection is a deterministic total order** (tier → priority →
  profile id) over the effective policy, journaled per candidate;
  Tier-2 profiles are never selected (increment C owns them).
- **Crash safety is a frozen ordering** of durable artifacts
  (attempt-started → fresh child → versioned terminal result carrying
  the RECORDED decision → idempotent state application → checkpoint).
  An attempt with no terminal result is `routing_attempt_indeterminate`
  — never replayed, never assumed failed; a result without its
  checkpoint applies the recorded decision WITHOUT relaunching, bound
  to the persisted identity (a changed registry cannot retarget it).
  "After a stop", below, says what each decision does.
- **No session ever crosses profiles or providers** — a new profile
  cold-starts its backend from repository + ledger state. Credential
  values exist only in the spawned child environment, and child
  output is secret-scrubbed before display or persistence.
- **Model identity is tri-state**: verified match, fail-closed
  `routing_model_identity_mismatch` (a substituting gateway is never
  rerouted around), or explicitly-unverified null — requested and
  effective are never conflated.
- **Reviewer independence is re-evaluated at every launch**: the
  gating reviewer's PROVIDER identity (primary) and model
  (conservative secondary) are checked against the active builder;
  a collision is terminal (`routing_reviewer_not_independent`), and
  the journal carries one closed tri-state
  (`independence=independent|not_independent|unevaluable`) —
  unevaluable is visible but never claimed as independence. The
  active builder identity lands in the run ledger
  (`routing_identity`, present only for routed runs — unrouted
  ledgers keep their pre-routing shape) and the peer-review request.

**After a stop.** When a start finds the latest attempt with a result and no
checkpoint, it applies the decision that result records, once, and writes the
checkpoint. It does not start that attempt's session again. Then the run goes
on as it would have:

- *success*: the run ends as after a session that just ended cleanly: done
  when every task is checked, parked when tasks remain, or one new launch
  when tasks remain and `--on-incomplete` is `relaunch`. The caps on attempts
  and wall-clock time do not turn it into a failure.
- *one retry*: the same profile is launched once more. A wait the result
  recorded before that retry is not repeated.
- *failover*: the pool cools until the recorded time, or the profile is
  disabled, and the next eligible profile is launched.
- *a policy denial, an unknown failure, a build or test failure*: the run
  ends with that reason, and nothing is launched.
- *a policy termination*: the run ends as `terminated_policy`, exit 6. It
  gets no checkpoint, as in a run that was not stopped.

A result that an earlier version wrote for an ordinary routed attempt has no
`schema_version`. It is refused as `routing_attempt_indeterminate`: nothing
is launched and nothing is changed.

### Tier-2 delegation + reconciliation (#109 increment C)

**Tier-2 is delegated bounded work, never another unrestricted
failover target.** A Tier-2 model never receives an open-ended run,
never self-reports success, and never lands anything without a Tier-1
gatekeeper. Increment C ships that contract end to end:

```bash
# one bounded packet, one fresh session, driver-owned verdicts
scripts/cooldown-supervisor.sh <feature> --routing --delegate <task-id>
# the promotion boundary: a Tier-1 reviewer judges the provisional work
scripts/cooldown-supervisor.sh <feature> --routing --reconcile <task-id>
```

- **Task route metadata** lives in `specs/<feature>/routing-tasks.yaml`
  (constrained dialect; closed classes `primary_only | tier1_only |
  tier2_fallback | tier2_preferred`; an absent file or task resolves
  `tier1_only`). A structural **safety floor** (nine closed
  categories: architecture, auth, crypto, security policy, DB
  migrations, dependency manifests, public API, CI/verification
  tooling, the routing artifacts themselves) is enforced at admission
  AND packet build — an unsafe `tier2_*` annotation is refused by
  name, never silently downgraded, and directory globs are tested by
  INTERSECTION with the tree, not by their literal text.
- **Packets are immutable and content-addressed**: the digest covers
  the canonical semantic envelope; id, filename, and diff-artifact
  locator all derive from it; verifier commands are quoted VERBATIM
  from `verification.yaml` under a constrained one-command grammar
  (wrappers, pipelines, quoting tricks, and control bytes are refused
  at build AND point of use — recorded bytes always equal executed
  bytes). Drift in the source artifacts refuses with
  `packet_provenance_drift`; nothing rebuilds silently.
- **Uncommitted changes of tracked files travel with the packet.** "What a
  packet starts from", below, has the details.
- **Execution is bounded by construction**: a dedicated worktree from
  the packet's recorded base and uncommitted changes, the minimal tool set
  always, and a
  driver-owned verdict chain — cumulative scope (every changed path
  decided by the T1 authority predicate, where the floor outranks the
  allowlist even for files that do not exist yet, and verifier/test
  files are never writable), a cumulative changed-line budget, then
  the packet's own verifiers. A moved file is a removal of the old path
  and an addition of the new one, both checked and both counted, and a
  worktree whose changes cannot be listed is refused. "What the scope
  check reads", below, has the details. The model's
  self-report is evidence, never a verdict. Bounded repair
  (`RC_MAX_REPAIR_ROUNDS`) with three named thrash reasons; availability
  failures ride B's failover machinery without consuming a repair round.
- **`verified_provisional` satisfies nothing**: a verified packet
  records full evidence (id + digest, diff sha, builder identity) in
  the driver ledger, and every completion gate PARKS while provisional
  work awaits reconciliation.
- **Reconciliation is crash-safe by construction**: judgment runs in
  a disposable copy — the canonical provisional worktree is immutable
  until a committed verdict, so a crashing reviewer can never damage
  the builder's verified work. Independence is fail-closed
  (`reconcile_not_independent`, `reconcile_independence_unevaluable`
  — promotion is impossible when independence cannot be positively
  established), the reconciler's `accepted` is re-verified by the
  driver (scope/budget/verifiers — a contradicted verdict never
  promotes), and `accepted` vs `accepted_with_changes` is derived
  from the actual diff. `rejected` reverts the packet.
- **Repositories can forbid Tier-2 outright**
  (`routing.tier2.delegation_enabled = false` in `automation.json` —
  restriction-only, promoted through the refused→implemented→tested
  path), and
  `./scripts/cct routing explain --feature <id> --task <task-id>` renders the
  task's route class, safety-floor evaluation, and the EFFECTIVE
  candidate legality — the same legality `--delegate` and the
  selector enforce, still pure configuration resolution.

#### What a packet starts from

You do not have to commit before you delegate. The packet records the commit
you are on and, beside it, a diff of your uncommitted changes to tracked
files: staged and unstaged edits, deletions, mode changes and binary files.
The base commit with that diff applied is the packet's starting state. The
session works on it, and the packet is judged by what the session changed
beyond it. Your own edits are never a scope violation, use none of the line
budget, and are in none of the patches in the packet's run directory, nor in
their hashes, so an accepted patch applies in your main worktree as you left
it.
A session that undoes one of your edits has changed that file. A revert goes
back to the starting state, with your edits in it.

- An untracked file does not travel. Stage a new file, or add it with
  `git add -N <file>`, to send it. When `--delegate` builds the packet, it
  prints how many untracked paths it left out and names up to five of them.
  Ignored files are not counted. The names are printed only; they
  are in no packet, prompt or journal.
- A submodule change does not travel, neither a moved pointer nor an edit
  inside it.
- A change you make in the main worktree after the packet was built does not
  reach the packet. `--delegate <task-id>` then builds a new packet for the
  new state, and the earlier one stays as it is.
  `--delegate <task-id> --packet <file>` continues the earlier one.
- When the recorded diff does not apply to the base commit, or the worktree
  does not read back as the starting state, the packet is refused as
  `packet_artifact_invalid` before any session, and no worktree is left. A
  packet that an earlier version built from a worktree with uncommitted
  changes is refused this way. `--delegate <task-id>` builds a new one.
- The recorded diff is a file your user can write. Each time the supervisor
  uses it within a run, it checks that the file still has the hash the packet
  records. A change is `packet_scope_violation`. Between runs it is one of
  the supervisor's own records (item 3 of "What the check does not cover").

#### What the scope check reads

The session of a packet runs as your user, so it can write the packet
worktree's own git state and the repository's. The supervisor therefore
lists, hashes, patches and reverts a packet worktree through a git
directory of its own, which it makes new each time in the packet's run
directory. It does not read the worktree's `.git` file, index, HEAD or
refs, replaced objects, the repository's configuration (or a per-worktree
one, or a file either includes), `info/exclude`, `info/attributes`, hooks
or a file-system monitor, and it runs no program they name. It does read
your user-level git configuration, and the `.gitignore` and
`.gitattributes` files in the worktree. Packet delegation needs git 2.29 or
later: with an older git, `--delegate` and `--reconcile` stop at the start,
naming the version found.

Besides a path outside the allowlist, these fail the packet as
`packet_scope_violation`, by name:

- a `.git` entry below the top of the worktree, unless the directory that
  holds it is ignored, and a submodule directory that is not empty: git
  lists nothing inside either;
- a `.gitignore` or `.gitattributes` that is added, changed or removed, even
  when the allowlist names it, and one that is hidden by ignore rules at the
  top or in a directory the starting state has;
- a test file, a rule file or a verifier script under a name that differs
  only in ASCII letter case (`CONFTEST.PY`), on every platform.

Files that the ignore rules keep out of the listing do not fail the packet.
The supervisor's journal has one `packet_ignored_files` event per check,
with their number and up to five of the paths. They are in no hash, no patch
and no promotion.

A refusal says `diff reverted` only when a new listing finds nothing left.
Ignored files may still be there: a revert does not remove them. Otherwise
the refusal names the worktree that still holds changes. A revert touches
no branch, index or file outside the packet worktree.

**Changed git settings refuse the packet.** Every other git command in the
repository does read its configuration and hooks, and they name programs git
runs. So the supervisor records them before a packet's session starts and
compares them when it has ended, before its own next git command there, and
again after the packet's verifiers. It covers the shared `config`, every
`config.worktree`, every file they include (whether or not the condition
holds), the `hooks` directory and any that `core.hooksPath` names (a relative
one at the top of the main worktree and of every linked one, except a
packet's own, where the scope check reads it), `info/attributes`,
`info/exclude`, the same in the submodules' git directories, and the files
that send git to another git directory (`.git` of a linked worktree or a
submodule, `commondir`). Reading them runs nothing they name. When a
supervisor was killed meanwhile, the next `--routing` run of the same feature
compares before it uses git. A record it finds emptied is refused too.

A difference is `packet_scope_violation`. The message names the files. Nothing
is undone: inspect them before you run any other git command in that
repository. The packet's worktree, or the reconcile copy, is left as it is.

The check cannot tell who made the change. If you or another session change
the settings while a packet runs, the packet is refused too. Common causes:
`git push -u`, or creating a branch that tracks a remote one (both write to
the shared `config`); adding or removing a per-worktree configuration
(`git sparse-checkout`, or removing a worktree that has one); and deleting a
worktree's directory without `git worktree remove`, or pruning it afterwards.
Where `core.hooksPath` is relative, making or removing a worktree, or editing
a hook in one, is a change too. That costs one rerun: `--delegate` again judges the work already done, without a new session,
and `--reconcile` again starts a new judgment. Settings that cannot be read
before the session are refused as `packet_artifact_invalid`.

**What a repository must be like.**

- A clean/smudge filter (Git LFS, say) or `core.autocrlf` must be set in the
  user-level configuration. `git lfs install` writes there by default. Line
  endings chosen by a `.gitattributes` in the base commit need no setting.
  When a fresh checkout of the base commit does not read back as that
  commit, the packet is refused as `packet_artifact_invalid` before any
  session, and the worktree is removed.
- A sparse checkout is not supported: the paths it leaves out read as
  removed.
- `.git/info/exclude` does not count in a packet worktree. A file that only
  it ignores is a changed path there.
- A packet cannot change `.gitignore` or `.gitattributes`, nor add one to a
  directory the starting state has. Such a task is Tier-1 work.
- A checked-out submodule fails the packet, whoever checked it out, a
  verifier command included.

**What the check does not cover.** It guards your own repository against a
careless or misbehaving model. It is not a sandbox.

1. *Ignored files.* A file that the starting state's rules (your uncommitted
   edits to them included) or your user-level ignore file ignore stays in the
   packet worktree, and the packet's verifiers run with it present. So does
   everything in a new directory that ignores its own content with a rule file
   inside it, as a tool's cache does. The journal reports such files, and they
   are absent from the reconcile copy, which is built from the patch alone.
2. *Between the listing and the verifiers.* A verifier runs the packet's own
   code, and a process the session left running can write at any time. A
   change made after the listing is not in that round's listing.
   `--reconcile` compares the worktree with the recorded hash again and
   refuses a difference.
3. *Outside the packet worktree.* The session's user can write the main
   worktree, other worktrees, your home and user-level git configuration,
   and the supervisor's own records in the run directory, the packet file and
   its recorded diff among them. Nothing here checks them, except the git
   settings named above and, within a run, the recorded diff. A session that
   rewrites the packet file and the recorded diff together, for a later run
   that is given that file, is not seen. A script outside those
   places that your settings already run can be rewritten unseen.
4. *A planted git setting is detected, not prevented and not undone.* The
   comparison does not see a setting planted outside the repository (in your
   user-level configuration), a change that is put back before the session
   ends or made after the comparison by a process left running, or what a
   planted program already did. The next packet takes the settings it finds
   as its starting point: a planted setting that you leave in place is not
   reported again, and every git command in the repository keeps running it.
5. *The object store.* The base commit is read from the repository's
   objects. A session that rewrites them on disk changes what the base is.
6. *Letter case outside ASCII.* On a disk that ignores case, a name that
   matches a protected one only through the folding of a non-ASCII letter is
   not recognised.
7. *A rename that changes only letter case*, on a disk that ignores case, is
   not listed. The content is unchanged, and a change to it is listed under
   the old name.

### Probe-verified recovery + failback (#109 increment D)

**Healthy recovery is evidence, not elapsed time.** Cooldown expiry
alone reaches at most `unknown`; D-managed cooldowns become
`probe_due`, and only real canary evidence can satisfy the recovery
threshold used by wake and failback.

```bash
# optional scheduler integration: one globally locked due pass
./scripts/cct routing tick --due --once
# same pass, also relaunch eligible unattended no-profile parks
./scripts/cct routing tick --due --once --wake
# explicit sole exit from auth-disabled; still requires a canary
./scripts/cct routing enable <profile-id>
```

- **Real probes** run a small inference through the profile's own
  credential and endpoint references. Tool-capable profiles must also
  pass a minimal tool canary. Its one command is a script in the
  probe's private directory, and a Claude Code backend may run it and
  nothing else: the probe allows that command alone, accepts no edits,
  and passes Claude Code a hook that blocks every other tool call
  whatever your own permission rules allow; a backend that asks for
  any other command fails the probe, and goes into cooldown, even for a
  well-meant one such as reading the script first or running it as
  `bash canary.sh`. When a backend you trust sits in cooldown, the
  profile's recorded reason and the journal's `probe_result` line say
  whether that was why: "the backend asked for a command beyond the
  canary's". A Claude Code probe also ends
  after four turns (`--max-turns 4`), so a backend that keeps asking for
  tools stops after a few requests and decides nothing; a Claude Code
  that refuses the option runs the probe without it, under a bound of its
  own, so that probe can take twice the bound, and says so. When
  your settings turn hooks off, the probe still runs, your own rules
  decide what the backend may run, and the journal says so
  (`probe_guard_off`): on the tick's stderr, which the live supervisor
  keeps in its own journal. Results are closed at `probe_pass`,
  `probe_fail`, `probe_unverifiable`, and the non-evidence
  `probe_deferred_caps`; missing or malformed evidence never becomes a
  provider failure. Every launch is reserved in the probe accounting
  ledger before execution, bounded in its own process group, and
  secret-scrubbed before classification. Success must be the
  run-specific value in a parsed backend result after surrounding
  whitespace normalization; an echoed prompt or stderr line cannot
  pass, and a non-JSON notice cannot hide a valid result or measured
  cost. Active routing paths are rebound to the private probe tree and
  credentials stay out of process argv. Probe sandboxes are removed
  after use.
- **Recovery timing** follows provider reset time, `Retry-After`, the
  earliest subscription `rate_limits.*.resets_at`, then bounded
  exponential backoff with deterministic jitter. A below-threshold
  pass stays due for another tick; abandoned in-flight probes become
  `unknown` and are rescheduled without changing success/failure
  counters. Unverifiable attempts and cap deferrals advance scheduling
  backoff without being mislabeled as provider failures.
- **Tick is scheduler-safe**: one dedicated global lock covers the
  whole due/probe/apply/wake pass, while short state publications use
  the existing atomic lock. A concurrent tick refuses immediately;
  an immediate second run with nothing due is a byte-level no-op. A
  live supervisor invokes this same path when a due recovery marker is
  the only selection blocker, so cron/launchd is optional for ordinary
  cooldown recovery. The CLI discovers ledgers under registered git
  worktrees by default; `--ledger-root <path>` selects an explicit
  shared ledger root. Wake passes the exact validated registry and
  ledger root to the relaunched supervisor.
- **Wake is explicit and closed**: only `--wake`, only unattended
  `routing_no_eligible_profile` dispositions, only after a candidate
  is probe-qualified, and never from a ledger-supplied command. The
  tick reconstructs this installation's supervisor invocation from a
  fixed flag list, validates structured run identity, and accepts only
  the supervisor's code-owned default caps and `on-incomplete=park`.
  Runs carrying non-default operator grants require manual resume; a
  mutable ledger cannot grant wider automatic execution. The tick claims a
  per-park generation before launch, and requires a durable startup
  acknowledgement. Live run locks and claimed generations prevent
  duplicate launches. A woken run starts a new eligibility window
  (journaled `routing_wake_window`), so it can select the profile whose
  recovery woke it; request-local exclusions and retry budgets carry
  over, as after an eligibility sleep. The reset is saved with its wake
  generation, so each wake makes it once: a relaunch of the same
  generation keeps its window, unless the supervisor stopped before
  saving the reset, in which case the relaunch makes it.
- **Failback happens only between attempts.** The preferred profile
  must meet the configured consecutive-probe threshold and dwell;
  the active fallback must independently meet its tenure dwell.
  `failback = "operator"` or repository
  `routing.recovery.auto_failback_enabled = false` pins the fallback.
  Pending `verified_provisional` work is reconciled through C's
  existing flow before the switch; a refusal parks that boundary and
  leaves failback retryable.
- **Operator policy owns behavior.** The user registry controls
  `healthy_probes_required` (default 2),
  `minimum_profile_dwell_sec` (default 300), and `failback`
  (`auto|operator`). Repository `routing.recovery` can only veto
  automatic wake or failback; it grants no endpoint, credential,
  probe, or execution authority.

Increment E is delivered in three parts. E1 (#260) ships the hybrid
routing benchmark scenario, control arms, outcome matrix, and the
`quality_fn: v1` routing-quality report — see the
[Benchmark Harness](../benchmarks/README.md)'s routing-quality
evaluation docs. E2 (#261) consumes those evidence sets read-only and
derives per-task shadow recommendations. E3 (#266) makes the §12
promotion conditions executable as five calibration gates and adds a
similarity (kNN) recommender beside the dominance one.

**None of it routes anything.** Learned routing stays out until an
operator acts on a `calibrated` verdict, and that verdict is evidence
for a decision a person makes — no key the router reads, no policy
surface, no code path that changes a routing decision, proven by
standing authority-guard tests rather than asserted. The gates are a
*safety* floor: read `agreement` beside them, since a recommender that
proposes nothing clears every gate honestly. See
[`scripts/session_analytics/README.md` § Calibration gates](../scripts/session_analytics/README.md#calibration-gates--shadow-knn-e3-of-109-issue-266).

### Refreshing the evidence: `cct refresh` (#574)

Routing evidence and benchmark baselines age as models, providers and the
harness change. `cct refresh` re-runs the evaluations behind the
Calibration panel and the Benchmark tab under explicit caps. It is **off by
default**, runs **no daemon**, and is **read-only toward live routing** — it
writes evidence only, never the registry, routing state or a policy.

Configure jobs in `~/.cct/refresh.json` (the CCT home; an example is
`shared/templates/refresh/refresh.json.example`):

```json
{
  "schema_version": 1,
  "jobs": [
    {
      "name": "routing-hybrid",
      "kind": "routing-eval",
      "preset": "hybrid-routing",
      "evidence_root": "~/.cct/routing-evidence",
      "cadence_sec": 86400,
      "caps": {"cost_usd": 5.0, "wall_clock_sec": 3600}
    },
    {
      "name": "aider-smoke",
      "kind": "benchmark",
      "benchmark": "aider-polyglot",
      "backend": "claude-code",
      "model": "claude-sonnet-4-8",
      "tasks": ["python/bowling"],
      "runs": 1,
      "cadence_sec": 86400,
      "caps": {"cost_usd": 2.0, "wall_clock_sec": 1800}
    }
  ]
}
```

Every key is closed. `caps` has exactly `cost_usd` and `wall_clock_sec`,
both required and greater than 0 (the `automation.json` cap shape — no
silent defaults); `cadence_sec` is greater than 0. A `routing-eval` job
names a shipped preset under `benchmarks/presets/` (or a path to a scenario
JSON) and an `evidence_root` that resolves to one of the configured
`routing_evidence_roots`. A `benchmark` job names an adapter, backend,
model, task subset and `runs` (optional `attempt_timeout_sec`). The whole
config and every path and adapter it names are validated before the first
job spends anything.

```bash
cct refresh --dry-run       # the plan, due state, caps and history-based estimates; writes nothing
cct refresh                 # run every job whose cadence has elapsed, once
cct refresh --force         # run every configured job now
cct refresh --job routing-hybrid
```

What a run does:

- **routing-eval** validates the preset and registry against the ordered
  arc before spending anything (initial preferred, a `quota_exhausted`
  failover on a later ordinary task, an ordinary task between that quota
  task and the next delegate — no delegate before the quota — a delegate
  task after it with an ordinary task after that, a tier1-only control,
  and a tier-2 builder whose provider and model differ from the preferred
  reconciler), derives the profiles from the registry, runs the scenario
  through the real supervisor and backends, and publishes a new evidence
  set under the job's evidence root (the existing set-atomic publisher,
  write-time redaction and manifest validation; provider/model in the
  manifest's `execution_identity`, harness identity in
  `toolchain_digest`). Every role that runs the backend — ordinary,
  sweep, delegate and reconcile — goes through the live harness. Declared
  provider *failure* events are injected deterministically at their task
  boundary and the real backend executes the attempts past the stream; a
  declared `success` event injects no transcript (the real backend runs
  that task).
  It then re-runs the held-out calibration evaluation so the persisted
  report binds the new corpus and the Calibration panel stops rendering it
  stale. Earlier sets are kept: the new set joins the corpus as history,
  so a verdict flip stays visible as a flip.
- **benchmark** runs the named subset into `benchmark_runs_root` and
  correlates the runs root into the store (the same path as
  `session-analytics correlate`), so the Benchmark tab shows the attempts.

Caps stop a job: wall clock is an absolute deadline from job start (every
child invocation is bounded by the time remaining to that deadline — a
late attempt gets only what is left, and the live harness launches no
backend once it has passed — and its process group is killed at the
deadline, so a hung backend cannot hold the lock forever; Ctrl-C or
SIGTERM kills the running child and backend and exits 130/143), and cost
is cumulative spend checked before the next invocation. In a live routing
evaluation only real backend attempts are priced: the deterministic replay
attempts injected for preset failure events are not, so a real attempt
after a replayed failure keeps its measured cost. The live harness
captures backend stderr separately from the transcript the supervisor
classifies and prices; on failure it writes the scrubbed tail to a side
file named in the failure reason, and on success discards it. Spend is a measured transcript `total_cost_usd`, else an
estimate from token usage and the operator price table, else unavailable —
and unavailable spend stops the job rather than continuing uncapped. A
wall-deadline kill keeps the reason `wall_clock_cap` even when the killed
transcript carries no cost. A job
that hits a cap writes a **partial result marked partial**: a dot-prefixed
`.partial-<job>-<stamp>/` directory under the evidence root (invisible to
evidence discovery, never a valid set or gate input) or a `partial.json`
marker in the benchmark run directory (`correlate` skips every run record
beneath it). A failed run (of either kind) also leaves a partial marked
`run_failed` — its paid work is kept for inspection and a failed benchmark
run is never ingested. A partial is never a verdict. Failed or capped jobs wait
`cadence_sec` plus a bounded exponential backoff before the next attempt;
routing evaluations honour the supervisor's provider cooldowns, and a
concurrent invocation refuses instead of queueing. Each attempt is recorded `in_progress` in
`~/.cct/refresh-state.json` before the job runs; an interrupted or crashed
attempt becomes a `failed` (`interrupted`) record with the normal backoff on
the next invocation. A benchmark run directory carries an `in_progress`
partial marker from creation until it completes outside every cap, so a
concurrent or later correlate never ingests it. The lock is
`~/.cct/refresh.lock`.

CCT runs no scheduler. Wire the one-shot command to whatever your machine
already runs:

```bash
# cron — hourly at :17
17 * * * * cd /path/to/code-copilot-team && ./scripts/cct refresh >> ~/.cct/refresh.log 2>&1
```

```ini
# systemd timer: ~/.config/systemd/user/cct-refresh.service + .timer
[Service]
Type=oneshot
WorkingDirectory=/path/to/code-copilot-team
ExecStart=/path/to/code-copilot-team/scripts/cct refresh

[Timer]
OnCalendar=hourly
Persistent=true
```

```xml
<!-- launchd: ~/Library/LaunchAgents/com.cct.refresh.plist -->
<plist version="1.0"><dict>
  <key>Label</key><string>com.cct.refresh</string>
  <key>ProgramArguments</key><array>
    <string>/path/to/code-copilot-team/scripts/cct</string>
    <string>refresh</string>
  </array>
  <key>WorkingDirectory</key><string>/path/to/code-copilot-team</string>
  <key>StartInterval</key><integer>3600</integer>
</dict></plist>
```

```yaml
# GitHub Actions — scheduled refresh (repository secrets hold provider credentials)
on:
  schedule:
    - cron: "17 * * * *"
jobs:
  refresh:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: ./scripts/cct refresh
        env:
          CCT_SA_DSN: ${{ secrets.CCT_SA_DSN }}
          CCT_SA_BENCHMARK_RUNS_ROOT: ${{ github.workspace }}/runs
```

The **Codex execution adapter** is delivered: `codex` is a first-class
auto-build backend (`CCT_AUTOBUILD_BACKEND=codex`, binary via
`CCT_CODEX_BIN`, optional `CCT_CODEX_MODEL`) and a selectable routing
profile backend in the cooldown supervisor, reusing the existing
result and checkpoint contracts. It runs `codex exec --json --sandbox
workspace-write --skip-git-repo-check -` with the prompt on stdin —
the same invocation the benchmark harness already drives, with codex's
own event stream normalized into the shared driver contract.

Because codex speaks JSONL while the supervisor's result boundaries are
line-anchored plain text, a codex round keeps **two views**: the raw
JSONL drives failure classification and the usage-limit scan (a rate
limit appears in an error event, never in the agent message), and a
decoded text view drives verdict parsing and the operator transcript.
Both are scrubbed; neither replaces the other.

Scope of what is demonstrated: unit tests over recorded codex
transcripts, driver-level tests with a mock codex, structural coverage
of the supervisor launch chains, and behavioural tests against a
transcript captured from codex-cli 0.147.0. What has **not** been run
is an end-to-end delegate/reconcile round driven by a live codex.
`effective_model` is null for codex attempts because no codex event
reports the model actually served.
