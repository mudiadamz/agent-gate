"""agent-gate: a tiny policy gate for AI agent tool calls."""

from .gate import (
    ApprovalRequired,
    BlockedByGate,
    Decision,
    DeniedByGate,
    Gate,
    guarded,
)
from .policy import ALLOW, ASK, DENY, PolicyError
from .rupiah import format_number, format_rupiah

__version__ = "0.2.0"

__all__ = [
    "Gate", "Decision", "guarded", "PolicyError",
    "BlockedByGate", "DeniedByGate", "ApprovalRequired",
    "ALLOW", "DENY", "ASK",
    "format_rupiah", "format_number",
]
