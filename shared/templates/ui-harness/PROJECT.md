# UI-Enhancement Harness (Add-On)

An **add-on bundle**, not a standalone project type. It gives any web project a
committed design-steering bundle plus a tool-agnostic visual-review loop that stops
AI-generated UI from converging on the generic "AI look." Layer it on top of a web
template (e.g. `web-dynamic`, `web-static`) or any existing frontend.

## What it ships

```
DESIGN.md            # committed art-direction steering (prose + machine-readable front-matter)
design/tokens.json   # DTCG design tokens (primitive → semantic); override the framework defaults
harness/             # tool-agnostic visual-review runner (any copilot can run it)
  package.json       # scripts: harness:init, harness:verify
  src/runner.ts      # orchestrator: boot → axe gate → anti-slop rubric → screenshot → pluggable critic
  src/audit.ts       # @axe-core/playwright WCAG 2.2 AA gate (zero critical to pass)
  src/rubric.ts      # deterministic anti-slop pre-filter (emoji-icon, default tokens, no landmarks, …)
  src/parity.ts      # parity mode: PNG read/write (Node zlib, no package), pixel diff with tolerance
```

## Scaffold it into a project

The bundle is installed at `~/.claude/templates/ui-harness/`. From your project root:

```bash
cp -r ~/.claude/templates/ui-harness/harness \
      ~/.claude/templates/ui-harness/design \
      ~/.claude/templates/ui-harness/DESIGN.md .
# add a root script so any copilot can invoke the loop:
#   "copilot:review": "cd harness && npm run harness:verify"
```

Then fill in `DESIGN.md` (use the `design-system` skill to derive art direction from
the app's business domain) and wire `design/tokens.json` into your styling layer
(Tailwind v4 `@theme` → CSS variables).

## Run the loop

```bash
cd harness && npm install && npm run harness:init   # one-time (downloads Chromium)
# start your dev server, then from the project root:
npm run copilot:review
```

- **Critic = agent** (default): the runner emits screenshots + a request; the driving
  agent (Claude Code `visual-reviewer`) reads the PNGs and scores them.
- **Critic = vision** (`CRITIC=vision`): the runner calls a vision LLM over HTTPS
  (key via `ANTHROPIC_API_KEY`/`VISION_API_KEY`) and gates via exit code — for
  copilots without a multimodal agent.

Config via env: `DEV_URL`, `ROUTES`, `BREAKPOINTS`, `DESIGN_MD`, `CRITIC`,
`VISION_MODEL`. Never auto-installs Playwright — if absent, it runs an HTTP-200 smoke
and SKIPs the visual pass (DOM rubric + critique need a browser); a dead server still fails.

Local consistency (when the phase changed screens that existed at the phase base):

- `CHANGED_ROUTES`: comma-separated routes the phase changed; each must be in
  `ROUTES`. Unset or empty turns the item off.
- `BASE_URL`: the address of a running instance of the app at the phase base
  (a throwaway `git worktree` started on another port). Required when
  `CHANGED_ROUTES` is set, unless the scope is `redesign`.
- `PHASE_SCOPE`: `redesign` skips the item; any other value is an error and
  the run stops, naming the variable.

The harness renders each changed route from `BASE_URL` at the widest breakpoint
into `tmp/ui-review/before/<label>.png`, beside the after screenshot of the same
label; it first removes the before renders an earlier run left there, and no
other file. A route the base answers with 404 or 410 is recorded `new`. Any
other error status, or a redirect to another address, fails the run: the base
did not answer for that route. Under the auto-build driver
(`CCT_VISUAL_REQUEST`) the three variables are ignored.

Parity mode (when the UI must match an existing screen — a migration or a rebuild):

- `REFERENCE_DIR`: a directory of reference images. Unset or empty turns parity
  off. Use an absolute path (`copilot:review` runs from `harness/`).
- `PARITY_THRESHOLD`: the lowest structural score a route may have, a whole number
  from 0 to 100; default 80. Read only when `REFERENCE_DIR` is set.

The reference of a route at a breakpoint is `<REFERENCE_DIR>/<name>@<width>.png`,
where `<name>` is the route without its leading and trailing `/`, other runs of
characters outside `[A-Za-z0-9_]` replaced by `_`, and `root` for `/`
(`/admin/users` → `admin_users@1440.png`). References must be 8-bit RGB or RGBA
PNGs without interlacing, of at most 67,108,864 pixels (3840×16384 fits); any other
file, a damaged one, and one with a transparent colour key (`tRNS`) are refused with
the remedy. Keep them out of `tmp/ui-review/parity/` and `tmp/ui-review/before/`: the
harness writes and removes its own images there, and refuses a `REFERENCE_DIR` in
either. `src/parity.ts`
compares each screenshot with its reference (a channel tolerance of 16 of 255) and
writes the pixel score into `critique-feedback.json` and a diff image into
`tmp/ui-review/parity/<label>.diff.png`; it first removes the diff images an earlier
run left there, and no other file. The pixel score is a signal and never gates: the critic scores structural
parity (layout, hierarchy, content present) and a route below the threshold fails;
where a reference conflicts with a `DESIGN.md` token, the token wins and the
conflict is listed.

References are committed to the project repository by default, under
`design/reference/`. A confidential reference belongs in a git-ignored directory
(add it to `.gitignore`) or outside the repository, with `REFERENCE_DIR` pointing at
it. Either critic sends the reference image to the model provider; the diff images
hold no reference pixels. Under the auto-build driver (`CCT_VISUAL_REQUEST`) both
variables are ignored.

## Skills & agent

- Read the `design-system` skill before building UI (derive direction, override the
  four defaults, enforce the anti-slop catalog + state coverage).
- Read the `visual-review` skill for the loop protocol and exit criteria.
- On Claude Code, the `visual-reviewer` agent drives the loop as the multimodal critic.

This governs **appearance and structure only** — a polished UI is not a secure
backend. Keep `security-review` in the loop for auth/data paths.
