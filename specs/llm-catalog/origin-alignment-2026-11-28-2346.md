# Origin alignment check — llm-catalog (#553, the example reaches vLLM directly)

Date: 2026-11-28 23:46 EST

Supersedes the 2026-11-27 23:12 record. Since then, #553, a documentation
correction that leaves #400 open, was reviewed, and its review asked for
one change to `spec.md`.

Origin sources: the 23:12 record's, and the review of #553 the owner
forwarded on 2026-11-28, which this record quotes in part.

## What changed in the spec, and why

| Review finding | Delivered in |
|---|---|
| "the spec scenarios use `spark-qwen` as the target Claude Code refuses, which now contradicts the shipped example" | `spec.md`, user scenario 3: the refused target, bound to an openai-responses endpoint, is now `responses-qwen`. The example's `spark-qwen` reaches vLLM directly and is supported. Scenarios 5 and 6 keep `spark-qwen`, as some other target, which fits the example |

The change renames an illustrative target; no requirement moves. The
review's other findings are in the cookbook, the example catalog and the
CHANGELOG, outside the spec.

## Mismatches

- **The 23:12 record's mismatches stand:**
  - managed settings are not read;
  - a variant name (`gpt-4o-mini` for `gpt-4o`) still matches;
  - the stub gateway speaks Anthropic Messages only;
  - a refused credential is an `unavailable` attempt;
  - the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
