"""Core loop detection for autonomous coding agent edit-fail-edit logs."""
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


_HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
_LINE_NUM_RE = re.compile(r"(:\d+|\bline \d+\b)", re.IGNORECASE)
_HUNK_HDR_RE = re.compile(r"^@@ .* @@$", re.MULTILINE)


class BreakerError(ValueError):
    """Raised when attempt logs or breaker configuration are invalid."""


@dataclass
class BreakerConfig:
    max_identical_diffs: int = 2
    max_recurring_traces: int = 3
    detect_oscillation: bool = True

    def __post_init__(self) -> None:
        if self.max_identical_diffs < 2 or self.max_recurring_traces < 2:
            raise BreakerError("Thresholds must be >= 2")


@dataclass
class AgentAttempt:
    step: int
    file_path: str
    diff_text: str
    error_trace: str = ""
    test_passed: bool = False
    resulting_hash: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any], default_step: int = 1) -> "AgentAttempt":
        if not isinstance(data, dict) or "file_path" not in data:
            raise BreakerError("Each attempt dict requires 'file_path'")
        return cls(
            step=int(data.get("step", default_step)),
            file_path=str(data["file_path"]),
            diff_text=str(data.get("diff_text", "")),
            error_trace=str(data.get("error_trace", "")),
            test_passed=bool(data.get("test_passed", False)),
            resulting_hash=str(data.get("resulting_hash", "")),
        )


@dataclass
class LoopAlert:
    kind: str  # identical_diff_repeat, recurring_stack_trace, oscillating_edit
    severity: str  # warning, critical
    trigger_steps: List[int]
    signature: str
    recommendation: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "trigger_steps": self.trigger_steps,
            "signature": self.signature,
            "recommendation": self.recommendation,
        }


@dataclass
class LoopAnalysis:
    should_halt: bool
    alerts: List[LoopAlert] = field(default_factory=list)
    pivot_prompt: str = ""
    failure_streak: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "should_halt": self.should_halt,
            "failure_streak": self.failure_streak,
            "alert_count": len(self.alerts),
            "alerts": [a.to_dict() for a in self.alerts],
            "pivot_prompt": self.pivot_prompt,
        }


def normalize_diff(diff_text: str) -> str:
    cleaned = _HUNK_HDR_RE.sub("@@", diff_text)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def normalize_trace(trace_text: str) -> str:
    if not trace_text.strip():
        return ""
    stripped = _HEX_ADDR_RE.sub("0xADDR", trace_text)
    stripped = _LINE_NUM_RE.sub(":LINE", stripped)
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    return hashlib.sha256("\n".join(lines[-5:]).encode("utf-8")).hexdigest()[:16]


class RetryLoopBreaker:
    """Monitors coding agent attempts and emits strategy-pivot alerts on unproductive loops."""

    def __init__(self, config: Optional[BreakerConfig] = None) -> None:
        self.config = config or BreakerConfig()

    def analyze(self, attempts: Sequence[AgentAttempt]) -> LoopAnalysis:
        if not attempts:
            return LoopAnalysis(should_halt=False, failure_streak=0)

        diff_steps: Dict[tuple, List[int]] = {}
        trace_steps: Dict[str, List[int]] = {}
        file_history: Dict[str, List[tuple]] = {}
        alerts: List[LoopAlert] = []
        seen_alert_keys = set()
        failure_streak = 0

        for att in attempts:
            if att.test_passed:
                failure_streak = 0
                diff_steps.clear()
                trace_steps.clear()
                continue

            failure_streak += 1
            d_sig = normalize_diff(att.diff_text)
            if att.diff_text.strip():
                key = (att.file_path, d_sig)
                diff_steps.setdefault(key, []).append(att.step)
                if len(diff_steps[key]) >= self.config.max_identical_diffs:
                    ak = ("identical_diff_repeat", key)
                    if ak not in seen_alert_keys:
                        seen_alert_keys.add(ak)
                        alerts.append(LoopAlert(
                            kind="identical_diff_repeat",
                            severity="critical",
                            trigger_steps=list(diff_steps[key]),
                            signature=d_sig,
                            recommendation=f"Stop reapplying identical diff on '{att.file_path}'; inspect root assumption.",
                        ))

            t_sig = normalize_trace(att.error_trace)
            if t_sig:
                trace_steps.setdefault(t_sig, []).append(att.step)
                if len(trace_steps[t_sig]) >= self.config.max_recurring_traces:
                    ak = ("recurring_stack_trace", t_sig)
                    if ak not in seen_alert_keys:
                        seen_alert_keys.add(ak)
                        alerts.append(LoopAlert(
                            kind="recurring_stack_trace",
                            severity="critical",
                            trigger_steps=list(trace_steps[t_sig]),
                            signature=t_sig,
                            recommendation="Error signature repeated without progress; read full failing fixture or escalate.",
                        ))

            if self.config.detect_oscillation:
                state_token = att.resulting_hash or d_sig
                hist = file_history.setdefault(att.file_path, [])
                hist.append((att.step, state_token))
                if len(hist) >= 3:
                    s1, t1 = hist[-3]
                    s2, t2 = hist[-2]
                    s3, t3 = hist[-1]
                    if t1 == t3 and t1 != t2:
                        ak = ("oscillating_edit", att.file_path, t1, t2)
                        if ak not in seen_alert_keys:
                            seen_alert_keys.add(ak)
                            alerts.append(LoopAlert(
                                kind="oscillating_edit",
                                severity="critical",
                                trigger_steps=[s1, s2, s3],
                                signature=f"{t1}<->{t2}",
                                recommendation=f"Agent is oscillating between two states on '{att.file_path}'; pivot approach.",
                            ))

        should_halt = any(a.severity == "critical" for a in alerts)
        pivot_prompt = ""
        if should_halt:
            kinds = ", ".join(a.kind for a in alerts)
            pivot_prompt = (
                f"LOOP DETECTED ({kinds}). Pause current edits, state why previous attempts failed, "
                "and propose a structurally different fix before modifying code again."
            )

        return LoopAnalysis(
            should_halt=should_halt,
            alerts=alerts,
            pivot_prompt=pivot_prompt,
            failure_streak=failure_streak,
        )
