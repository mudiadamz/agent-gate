"""Shared test fixtures."""

import copy

TEST_POLICY = {
    "default": "deny",
    "circuit_breaker": {"max_identical_failures": 3},
    "mask_args": ["token"],
    "rules": [
        {"tool": "read_*", "action": "allow"},
        {"tool": "send_mass_email", "action": "deny", "reason": "email massal dilarang"},
        {
            "tool": "pay",
            "action": "allow",
            "limits": {"amount": {"max": 100000, "unit": "rupiah"}},
        },
        {
            "tool": "transfer",
            "action": "allow",
            "limits": {"amount": {"max": 5000000, "unit": "rupiah", "if_over": "deny"}},
        },
        {"tool": "delete_*", "action": "ask"},
        {"tool": "drop_*", "action": "ask"},
        {"tool": "git_push", "action": "allow"},
        {
            "tool": "git_push",
            "when_args": {"branch": ["main", "master"]},
            "action": "ask",
            "reason": "push ke main selalu butuh persetujuan manusia",
        },
        {"tool": "call_api", "action": "allow"},
    ],
}


def policy(**overrides):
    """A fresh copy of the test policy, with top-level keys overridden."""
    result = copy.deepcopy(TEST_POLICY)
    result.update(overrides)
    return result
