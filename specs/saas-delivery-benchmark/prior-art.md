# Prior art: public benchmarks and studies, read before designing tasks

Searched on 2026-12-27 with general queries only. Each row was checked
against the source linked in it. A dagger (†) marks a detail that was read
through an automated summary of the full text and should be re-read before it
is quoted anywhere public. Most 2026 arXiv items are preprints. Nothing here
is copied from a source.

## The answer

**No public benchmark fits** "feature work on an existing SaaS application,
with migrations, integrations, regressions and browser checks, scored by
checks the agent cannot see, small enough for one Mac". The recommendation:

- **Write** the tasks (spec D1), on a public MIT-licensed starter.
- **Imitate** the check design of the best public sets (listed at the end).
- **Do not adopt** a public task set as the core. The closest (DeepSWE) is
  public since July 2026, is not SaaS-shaped as a set, and was not shown to
  run on this machine.
- **Do not adopt a new harness.** Harbor would do the hidden-check part
  well, but the issue asks to use this repository's runner. Its two ideas
  that matter (checks arrive only at verification; grading in a clean
  environment) are taken into FR-8 and FR-11.

## Comparison

"Hidden" answers: can the agent see the checks that score it?

| Benchmark | Measures; unit | Hidden checks | Licence (code / data) | Contamination | Cost and infrastructure | Fit here |
|---|---|---|---|---|---|---|
| [SWE-bench Verified](https://github.com/SWE-bench/SWE-bench) ([paper](https://arxiv.org/abs/2310.06770)) | Fixing a GitHub issue in a Python library; 500 tasks | By protocol only | MIT / none stated | High and documented: [OpenAI stopped using it](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) in February 2026 after finding flaws in most of an audited hard subset and models that reproduce the reference patches | Docker, large images | Poor: bug fixes in libraries, contaminated. The repository already has an adapter for it |
| [SWE-bench Pro](https://arxiv.org/abs/2509.16941) ([V2](https://github.com/scaleapi/SWE-bench_Pro-os/blob/main/v2/README.md)) | Longer issues; 642 public tasks in V2 | Yes; V2 grades again on a clean image | MIT / none stated; repositories copyleft | Public split exposed; private splits exist. [OpenAI estimated about 30% of tasks broken](https://openai.com/index/separating-signal-from-noise-coding-evaluations) in July 2026 | Harbor, another processor architecture | The clean re-grade is worth copying; the tasks are not |
| [SWE-bench-Live](https://github.com/microsoft/SWE-bench-Live), [SWE-rebench](https://swe-rebench.com/) | Fresh issues, refreshed | By protocol | MIT; CC-BY-4.0 data | Dated windows limit it | Docker; SWE-rebench shows about 0.5 to 7 US dollars a problem† | Weak: still issue fixes |
| [Terminal-Bench](https://github.com/harbor-framework/terminal-bench) ([paper](https://arxiv.org/abs/2601.11868)) and [Harbor](https://github.com/harbor-framework/harbor) | Terminal tasks; 63 to 89 by version | Yes; tests are uploaded only for verification, optionally in a [separate sandbox](https://docs.harborframework.com/news/separate-verifier-sandboxes) | Apache-2.0 | Versioned, with a canary | Docker or cloud | Tasks do not fit; the harness design does |
| [SWE-Lancer](https://arxiv.org/abs/2502.12115) ([code](https://github.com/openai/frontier-evals/tree/main/project/swelancer)) | Paid freelance tickets on one product, graded by browser tests; 198 runnable | Yes | MIT | Possible, by the authors' own account | About 14 GB an image; valid runs need Linux | The right style of check; not practical on a Mac |
| [Aider Polyglot](https://github.com/Aider-AI/polyglot-benchmark) | Small exercises in six languages | Tests visible | None stated | Public exercises | Light | Poor. Already an adapter here |
| [LiveCodeBench](https://github.com/LiveCodeBench/LiveCodeBench) | Contest problems | Yes (not verified) | MIT / CC | Dated; newest release ends April 2025 | Light | Poor |
| [RE-Bench](https://github.com/METR/RE-Bench) | Seven ML research environments; archived | Not checked | MIT | | Heavy | None |
| [DeepSWE](https://arxiv.org/abs/2607.07946) ([code](https://github.com/datacurve-ai/deep-swe), [board](https://deepswe.datacurve.ai/)) | Original features on existing repositories; 113 tasks, 5 languages | Yes, a separate container | Apache-2.0; permissive repositories | Tasks were never upstream, but are public since July 2026 | Board averages run from about 0.24 to 11.84 US dollars a task†; the one image inspected is for another processor | **Closest in design.** A source of ideas, and of anchor tasks later |
| [FeatureBench](https://github.com/LiberCoders/FeatureBench) ([paper](https://arxiv.org/abs/2602.10975)) | Features in 24 Python libraries; 200 tasks | New-behaviour and regression tests | MIT / MIT | Refreshable | Docker; about 7.5 million input tokens a task with Claude Code | Medium: libraries, not applications |
| [FeatBench](https://arxiv.org/abs/2509.22237), [FEA-Bench](https://arxiv.org/abs/2503.06680), [NoCode-bench](https://arxiv.org/abs/2507.18130), [SWE-Dev](https://arxiv.org/abs/2505.16975) | Features mined from pull requests | New-behaviour and regression tests | MIT where stated | Mined from public history | Docker | Medium |
| [FeatureArc](https://arxiv.org/abs/2610.37434), [FeatureLoop](https://arxiv.org/abs/2610.35488) | Features in several stages; requirements that change | Yes† | Not found | | Not reported | Good ideas; data not located |
| [Web-Bench](https://arxiv.org/abs/2505.07473) ([code](https://github.com/bytedance/web-bench)) | Web features in sequence, browser tests | Errors shown on retry | Apache-2.0 / CC-BY-4.0 | Public | One image | Useful browser-test examples |
| [BaxBench](https://arxiv.org/abs/2502.11844) ([code](https://github.com/logic-star-ai/baxbench)) | A backend from an API description, with functional tests and real exploits | Tests outside the application | MIT / MIT | Public | Docker; macOS supported | The right style for API and authorization checks |
| [Vibe Code Bench](https://arxiv.org/abs/2603.04601) | Whole web applications from nothing, graded by a browser agent | Half held out | Not standard | | Heavy | Not feature work; the grader is a model and its choice changes the result |
| [Commit0](https://arxiv.org/abs/2412.01769), [DevEval](https://arxiv.org/abs/2403.08604) | Libraries or projects from a specification | Tests visible by design | | | | Poor |
| [DORA metrics](https://dora.dev/guides/dora-metrics/) and the [2025 report](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf) | Delivery of running services, by survey | Not a task score | | | | Words only: "rework" and "change failure" are the leader's vocabulary, and the summary may use them only for what this run measured |
| [METR's developer trial](https://arxiv.org/abs/2507.09089) and its [2026 update](https://metr.org/blog/2026-02-24-uplift-update/) | Human time on real tasks, randomised per task; 16 developers, 246 tasks | | | | People, months | A warning: developers believed they were faster while the measurement said slower, and the follow-up's data were judged unreliable by its own authors†. Human time is not measured in this plan and must not be implied |

## Scaffold, review and process: what others found

These set expectations for the size of an effect. None measured CCT.

- **The model matters more than the scaffold.** One crossed study puts most
  of the variance on the model and 5 to 14% on the scaffold
  ([2611.41619](https://arxiv.org/abs/2611.41619)). On FeatureBench the same
  model scored 11.0% in one agent and 10.5% in another
  ([2602.10975](https://arxiv.org/abs/2602.10975)).
- **A reviewer helps a weak coder much more than a strong one.** With one
  review and one revision a weak coder rose from about 27% to 53% and a
  strong one from about 72% to 75%†
  ([2607.06065](https://arxiv.org/abs/2607.06065)).
- **Who reviews whom can flip the sign.** One pairing gained 18 points and
  the reverse pairing lost 9, with a reviewer that could not run code
  ([2607.21656](https://arxiv.org/abs/2607.21656)). Twelve issues with a
  reviewer from another provider changed nothing
  ([2611.10098](https://arxiv.org/abs/2611.10098)).
- **One outside "that is wrong" plus a repair round** lifted completion from
  51% to 59% ([2611.02207](https://arxiv.org/abs/2611.02207)). This is why
  spec D3 proposes the `plain-recheck` arm.
- **Process files are not free.** Context files did not raise success and
  added more than 20% cost ([2602.11988](https://arxiv.org/abs/2602.11988));
  one rules file cost an agent a third of its hidden-test score
  ([2611.27112](https://arxiv.org/abs/2611.27112)); an observational study
  of 88,052 pull requests found no fewer defects with specification
  artifacts ([ESEM 2026](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESEM.2026.84)).
- **Agents pass what they can see.** A gap between visible and held-out
  tests persists and grows with the size of the code
  ([2605.21384](https://arxiv.org/abs/2605.21384)); hiding the tests nearly
  ended test tampering ([2510.20270](https://arxiv.org/abs/2510.20270));
  weak tests let wrong patches pass in public sets
  ([2410.06992](https://arxiv.org/abs/2410.06992),
  [2506.09289](https://arxiv.org/abs/2506.09289)); a quarter of failed
  runs in one study claimed success with made-up evidence
  ([2607.09510](https://arxiv.org/abs/2607.09510)).
- **Passing tests is not the same as acceptable work.** Maintainers would
  have merged far fewer test-passing patches than the grader passed†
  ([METR, March 2026](https://metr.org/notes/2026-03-10-many-swe-bench-passing-prs-would-not-be-merged-into-main/)).
  Measure 1 of the spec carries this limit.
- **Two informal plugin comparisons** are the nearest precedents and show
  two traps: in one, every run of every arm passed every hidden test, so
  nothing could be told apart†
  ([write-up](https://skills.pub/en/blog/claude-code-skills-we-actually-ran));
  the other ran each cell once
  ([repository](https://github.com/mashhoodr/egm-vs-superpowers-experiment)).

## Statistics

[Miller 2024](https://arxiv.org/abs/2411.00640): report paired differences
with their interval; treat the task, not the attempt, as the unit; average
repeated attempts within a task and never pool them as independent; repeats
have diminishing returns. The spec's FR-25 follows this. The detectable
sizes are calculated in `power/power.py`, not taken from a paper.

## Properties of check design taken from these

1. New-behaviour checks and regression checks, kept apart (SWE-bench and
   every feature benchmark above).
2. The reference solution passes everything and the untouched start fails
   every new-behaviour check (SWE-bench Pro V2's gate).
3. Checks see only public behaviour, and every assertion follows from the
   brief (DeepSWE's audit of its own verifier).
4. A second reader looks for assertions the brief does not support
   (the weak-test and broken-task findings).
5. Grade a saved tree in a clean environment, more than once (SWE-bench Pro
   V2, Harbor).
6. Plausible wrong solutions that must fail (prompted by the weak-test
   findings; not seen stated as a rule in a source).
7. Scripted browser checks, never a model as judge (Vibe Code Bench's
   grader disagreement).
8. Tasks and checks stay private until the run is over (SWE-bench Pro's
   private splits; ImpossibleBench's finding on hidden tests).

## Not verified

- Licence or public location of FeatureArc and FeatureLoop data; a data
  licence for SWE-bench Verified and SWE-bench Pro.
- Whether DeepSWE, Terminal-Bench or SWE-bench Pro images run acceptably on
  Apple Silicon. Only one DeepSWE image was inspected.
- The per-task dollar figures marked †, and the token figure for
  FeatureBench beyond its paper.
- The 2024 DORA report's figures (read through a search excerpt only), so
  they are not quoted here.
- Whether the starter repository's test suite and Compose stack run on this
  Mac as its README describes. Its licence, stack and commands were read
  from its README and `backend/README.md` on 2026-12-27; nothing was run.
