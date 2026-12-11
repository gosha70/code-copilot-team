# Every built-in judge satisfies the record contract's Judge protocol (FR-5).

from __future__ import annotations

from agentic_records.protocols import Judge

from session_analytics._register import register_all
from session_analytics.judge import ollama_judge, openai_judge, session_judge
from session_analytics.judge.registry import get_judge, list_judge_ids

from session_analytics.tests.support import RegistryResetTestCase, packaged_config

_MODEL = "contract-test-model"


class TestJudgesSatisfyContract(RegistryResetTestCase):
    def test_every_registered_judge_is_a_contract_judge(self) -> None:
        with packaged_config():
            register_all()
            families = list_judge_ids()
            self.assertEqual(
                set(families),
                {session_judge.JUDGE_FAMILY, ollama_judge.JUDGE_FAMILY, openai_judge.JUDGE_FAMILY},
            )
            for family in families:
                with self.subTest(judge=family):
                    judge = get_judge(family, _MODEL)
                    self.assertIsInstance(judge, Judge)
                    self.assertEqual(judge.judge_id, family)
