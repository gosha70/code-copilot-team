# S10 review rulings — the gate during a run, the probe's leftovers, a catalog that fails

The review of PR 582 (S10) at `ea4d339` found two things to fix before merge
and three nits. The two fixes are defects and were made as found; the owner
ruled on the three nits on 2026-12-06.

## Fixed: the probe did not scrub an llm profile's credential

The routing probe scrubbed only a key it wired itself. For a profile that
names a catalog target it wires nothing, because the launcher reads the
credential, so a child that printed the credential kept it in the probe's
transcript. The supervisor's launch already scrubbed that case. The probe now
scrubs the target's credential the same way, named by its variable.

## Fixed: the new tests failed under a caller's gateway variables

With `ANTHROPIC_BASE_URL` exported, the checks that the supervisor "wires no
endpoint or credential" failed: the stub harnesses, which stand in for
launchers that clear those variables, saw the caller's own. The three routing
suites concerned now start without the caller's Anthropic gateway variables,
as CI does.

## Nit 1: the gate was read once, at the start of a run

Whether a target had passed its test was read at supervisor startup and kept
for the run, which can last hours. A target whose test was voided during a run
(by a `cct llm edit` of its model, say) was still selected; the launcher
refused it, and the run parked as an unclassified failure instead of skipping
to the next profile.

The owner: "Check before each selection". The supervisor reads each llm
profile's test state again before every selection (build, delegate,
reconcile): a voided target is skipped and journaled, as ruling 2 of
2026-12-03 says, and one tested during the run becomes eligible.

The re-check of `aec9814` found that the check read the catalog the run
started with: it saw a changed test record, but not a model changed in the
catalog file during the run. That fell short of the ruling, so it was fixed
under it, with no new ruling: the supervisor parses the catalog again before
each selection, in its own shell, so the gate and the launch identity it
journals both follow an edit. A catalog that has become invalid during a run
refuses every llm profile until it is valid again, and the other profiles
keep routing.

### The re-check of `d1f1661`: the profile's own record

The re-check of `d1f1661` found that the check followed an edit, but the
run's record of the profile did not. A target edited and tested again during
a run would be launched on the new values, while the profile's provider,
model, endpoint, credential reference and `data_policy` in the run, and the
identity its observations are keyed by, stayed the ones the run started
with. The attempt's record would then be false.

The owner, on 2026-12-07: "Fix it here". For the rest of the run, an llm
profile is refused once its catalog entry gives its identity tuple other
fields than the run started with, and the journal names the change. The
next run takes the edit. An edit outside those fields (an endpoint's auth
header, say), once tested again, launches as before, and the journal
records its launch identity.

## Nit 2: each probe of an llm profile left a session stamp

The probe runs the launcher with `--llm`, and the launcher stamps every such
session, the probe's throwaway one included, with the probe's private
directory as its project. A run of the launcher, headless, confirmed it.

The owner: "The probe removes its stamp". After the probe, the stamps whose
project is the probe's own directory are removed, and no other.

## Nit 3: an invalid catalog stops routing for the whole registry

While a profile names an llm, a missing or invalid catalog makes the registry
fail validation, so routing stops for every profile, ordinary ones included.
The owner: "Say so in the guide". Behaviour unchanged; `docs/llm-routing.md`
says it.
