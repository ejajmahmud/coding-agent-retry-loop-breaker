"""CLI for Coding Agent Retry Loop Breaker."""
import argparse
import json
from pathlib import Path
from typing import List, Optional
from .core import AgentAttempt, BreakerConfig, BreakerError, RetryLoopBreaker


_DEFAULT_LOG = [
    {"step": 1, "file_path": "parser.py", "diff_text": "+x = int(v)", "error_trace": "ValueError at parser.py:10", "test_passed": False},
    {"step": 2, "file_path": "parser.py", "diff_text": "+x = int(v)", "error_trace": "ValueError at parser.py:12", "test_passed": False},
]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Detect unproductive retry loops in coding agent logs")
    parser.add_argument("--log-json", help="Path to JSON list of agent attempt objects")
    parser.add_argument("--max-identical", type=int, default=2, help="Identical diff threshold")
    parser.add_argument("--max-traces", type=int, default=3, help="Recurring trace threshold")
    args = parser.parse_args(argv)

    try:
        raw = json.loads(Path(args.log_json).read_text(encoding="utf-8")) if args.log_json else _DEFAULT_LOG
        attempts = [AgentAttempt.from_dict(item, idx + 1) for idx, item in enumerate(raw)]
        breaker = RetryLoopBreaker(
            BreakerConfig(max_identical_diffs=args.max_identical, max_recurring_traces=args.max_traces)
        )
        analysis = breaker.analyze(attempts)
        print(json.dumps(analysis.to_dict(), indent=2))
        return 0
    except (BreakerError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
