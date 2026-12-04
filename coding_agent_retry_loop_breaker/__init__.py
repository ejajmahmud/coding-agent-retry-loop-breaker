"""Coding Agent Retry Loop Breaker: detect edit-fail-edit loops and trigger strategy pivots."""
from .core import (
    AgentAttempt,
    BreakerConfig,
    BreakerError,
    LoopAlert,
    LoopAnalysis,
    RetryLoopBreaker,
)
__version__ = "0.1.0"
