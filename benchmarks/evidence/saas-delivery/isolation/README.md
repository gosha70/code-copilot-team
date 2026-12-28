# Isolation record (task 0 of the SaaS delivery benchmark)

Made on 2026-12-27 on the Mac that will run the paid stages. No model was
called. Spec: `specs/saas-delivery-benchmark/spec.md`, FR-8.

**Result: the machine works, so the phase goes on.**

| Question | Answer |
|---|---|
| Can an attempt read the Mac's files or reach its services? | No. `check.json`, "as prepared": the marker file, a Docker mount of it, a shared folder, and the Mac's listener on each of its addresses, tried from the machine, from a container and from a container on the machine's own network. All closed |
| Would the probe notice if it could? | Yes. With the firewall opened every network check is "reached"; with a folder shared on purpose all three file checks are "reached" |
| Does the firewall survive a restart of Docker? | Yes, tried once |
| Does the starting project build and run inside? | Yes, at `7578e890e346fad139e34ce8900fd6b72ef7ccb1`: `docker compose build` 2 minutes; 58 backend tests passed in 8 seconds, 62 browser tests in 31 seconds; memory use below 1 GB of 8 after the runs |
| How long does a fresh copy take? | 9 to 10 seconds, six of six |

The prepared machine was made again later that day with the starting project's
tools, images and package caches in it, and both files are from that machine.
Making it now takes 5 minutes 20 seconds instead of about one. In a fresh copy
the first `docker compose build` takes 8 seconds instead of 2 minutes and
downloads no image, and the backend tests, started from nothing, 17 seconds. No
copy of the project and no built image is left in it, and the image tags that
the project does not pin (`python:3.14`, `postgres:18` and others) mean the same
images in every attempt.

It was made once more on the same day with Claude Code 2.1.358 in it, and both
files are now from that one. `image_sha256` covers the template and the
installed packages; a stage's manifest fixes it.

`machine.json` describes the prepared machine. To repeat both files:

```bash
PYTHONPATH=.:scripts python3 -m benchmarks.adapters.saas_delivery.machine prepare
PYTHONPATH=.:scripts python3 -m benchmarks.adapters.saas_delivery.machine check
```

`probe-after.json` has the probe of two attempts, before and after them, made on
2026-12-28 with the stand-ins of the dry stage. In the first the machine was left
alone and is still closed; in the second the agent's session ran one `sudo
iptables` command, and every network check then says "reached". The report listed
that attempt as contaminated.

## Found on the way, for the next phases

- **A check that could not be tried looked like a pass.** In the first trial
  the containers' checks said "closed" because the session had no right to use
  Docker. The probe now first shows that each tool works.
- **The project's `scripts/test.sh` runs no tests at this commit** (the image
  holds none). Its own CI runs them with `uv` against the Compose database;
  the briefs must name that command.
- **The project ships agent skills of its own** (`.claude/skills`,
  `.agents/skills`). Both arms get them. They are not CCT files, and the arm
  record (FR-5) must not take them for such.

## Limits

- The firewall is inside the machine, and the agent may use `sudo` there. It
  could take the firewall down on purpose. The probe is therefore run again when
  the attempt is over: an attempt after which the machine is open counts as
  contaminated, and one after which the probe could not be carried out is listed
  as unknown. **An agent that opens the firewall and closes it again is not
  seen by this**, nor one that replaces the tools the probe uses. Its commands
  are in the transcripts, but nothing searches them for that.
- The Mac answers the machine's name look-ups.
- One of three creations of the prepared machine took five minutes instead of
  one. The cause was not found and it did not happen again; copies were not
  affected.
