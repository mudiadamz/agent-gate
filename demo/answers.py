"""Writes answers.json: what examples/policy.json decides for everything the demo page can ask.

    python demo/answers.py

The page only shows them, so it needs no server. Run it again when the policy or the reasons change."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from agent_gate import Gate  # noqa: E402

AMOUNTS = range(10_000, 500_001, 10_000)    # the page's slider


def decide(tool, args, failures=0):
    """The gate's answer; failures: how often the same call failed just before."""
    with tempfile.TemporaryDirectory() as folder:
        gate = Gate(os.path.join(ROOT, "examples", "policy.json"), audit_log=os.path.join(folder, "audit.jsonl"),
                    state_file=os.path.join(folder, "state.json"))
        for _ in range(failures):
            gate.record_failure(tool, args, "HTTP 503")
        got = gate.check(tool, args)
    return {"outcome": got.outcome, "reason": got.reason}


def answers():
    out = {"pay %d" % amount: decide("pay", {"amount": amount, "recipient": "supplier"}) for amount in AMOUNTS}
    out["shipping"] = decide("check_shipping", {"city": "Bandung"})
    out["shipping, failed 3 times"] = decide("check_shipping", {"city": "Bandung"}, 3)
    out["delete"] = decide("delete_customers", {})
    out["mass email"] = decide("send_mass_email", {})
    return out


if __name__ == "__main__":
    with open(os.path.join(HERE, "answers.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(answers(), ensure_ascii=False, indent=1) + "\n")
