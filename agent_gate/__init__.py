"""agent-gate: a tiny policy gate for AI agent tool calls."""

from .chain import VerifyResult, verify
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

__version__ = "0.4.0"

__all__ = [
    "Gate", "Decision", "guarded", "PolicyError",
    "verify", "VerifyResult",
    "BlockedByGate", "DeniedByGate", "ApprovalRequired",
    "ALLOW", "DENY", "ASK",
    "format_rupiah", "format_number",
]
