import contextlib
import io
import json
import unittest
from coding_agent_retry_loop_breaker import AgentAttempt, BreakerConfig, RetryLoopBreaker
from coding_agent_retry_loop_breaker.cli import main


class TestCodingAgentRetryLoopBreaker(unittest.TestCase):
    def test_detects_identical_diff_repeat(self):
        attempts = [
            AgentAttempt(1, "api.py", "@@ -1 +1 @@\n+timeout=5", "TimeoutError at 0x10a:12", False),
            AgentAttempt(2, "api.py", "@@ -9 +9 @@\n+timeout=5", "TimeoutError at 0x10b:19", False),
        ]
        res = RetryLoopBreaker().analyze(attempts)
        self.assertTrue(res.should_halt)
        self.assertEqual(res.alerts[0].kind, "identical_diff_repeat")
        self.assertIn("LOOP DETECTED", res.pivot_prompt)

    def test_detects_recurring_stack_trace_across_different_diffs(self):
        attempts = [
            AgentAttempt(1, "db.py", "+pool=1", "KeyError: 'dsn'\n  File db.py, line 10", False),
            AgentAttempt(2, "db.py", "+pool=2", "KeyError: 'dsn'\n  File db.py, line 14", False),
            AgentAttempt(3, "db.py", "+pool=3", "KeyError: 'dsn'\n  File db.py, line 18", False),
        ]
        res = RetryLoopBreaker(BreakerConfig(max_recurring_traces=3)).analyze(attempts)
        self.assertTrue(res.should_halt)
        self.assertTrue(any(a.kind == "recurring_stack_trace" for a in res.alerts))

    def test_detects_oscillating_edit_and_resets_after_pass(self):
        attempts = [
            AgentAttempt(1, "cfg.py", "+v=1", "err1", False, resulting_hash="hA"),
            AgentAttempt(2, "cfg.py", "+v=2", "err2", False, resulting_hash="hB"),
            AgentAttempt(3, "cfg.py", "+v=1", "err1", False, resulting_hash="hA"),
        ]
        res = RetryLoopBreaker().analyze(attempts)
        self.assertTrue(any(a.kind == "oscillating_edit" for a in res.alerts))

        passing_reset = [
            AgentAttempt(1, "cfg.py", "+v=1", "err1", False),
            AgentAttempt(2, "cfg.py", "+v=2", "", True),
            AgentAttempt(3, "cfg.py", "+v=1", "err3", False),
        ]
        res_ok = RetryLoopBreaker().analyze(passing_reset)
        self.assertFalse(res_ok.should_halt)
        self.assertEqual(res_ok.failure_streak, 1)

    def test_cli_main_default(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["should_halt"])
        self.assertEqual(data["alerts"][0]["kind"], "identical_diff_repeat")


if __name__ == "__main__":
    unittest.main()
