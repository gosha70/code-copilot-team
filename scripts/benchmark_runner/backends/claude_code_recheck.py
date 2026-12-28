# benchmark_runner.backends.claude_code_recheck — the arms without CCT.
#
# ``plain`` is one headless Claude Code session with an empty configuration
# directory; ``plain-recheck`` adds one more turn in the same session with a
# fixed text (specs/saas-delivery-benchmark, FR-2). Both work inside the
# attempt's machine and only from a stage of that benchmark; everything they
# share with the ``cct`` arm is in benchmarks/adapters/saas_delivery/arm.py.

from __future__ import annotations

from pathlib import Path

from benchmarks.adapters.saas_delivery import records as R
from benchmarks.adapters.saas_delivery.arm import Arm, Guest, Work
from benchmarks.adapters.saas_delivery.sessions import session_id

PLAIN_FAMILY = "saas-plain"
RECHECK_FAMILY = "saas-plain-recheck"


class PlainBackend(Arm):
    backend_id = PLAIN_FAMILY

    def do(self, guest: Guest, task_id: str, prompt: str, work: Work) -> None:
        work.session(guest, R.ROLE_BUILD, "build", prompt)


class RecheckBackend(Arm):
    backend_id = RECHECK_FAMILY

    def do(self, guest: Guest, task_id: str, prompt: str, work: Work) -> None:
        messages = work.session(guest, R.ROLE_BUILD, "build", prompt)
        if work.end != R.END_HANDED_OFF:
            return
        guest.keep_tree(R.TREE_FIRST)
        work.session(guest, R.ROLE_FIX, "recheck", guest.manifest["prompts"]["recheck"],
                     resume=session_id(messages))

    def bring_records(self, guest: Guest, folder: Path) -> None:
        if guest.has_tree(R.TREE_FIRST):
            guest.get_tree(R.TREE_FIRST, folder / R.FIRST_TREE_DIR)

