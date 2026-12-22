import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from agent_gate import ALLOW, DENY, DeniedByGate, Gate, PolicyError, guarded, verify
from agent_gate.breaker import _parse, _save
from tests.helpers import policy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALL = ("call_api", {"url": "x"})


class StateTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state.json")
        self.log = os.path.join(self.tmp.name, "audit.jsonl")

    def gate(self, **overrides):
        return Gate(policy(**overrides), state_file=self.state)

    def fail_calls(self, count, call=CALL):
        for _ in range(count):
            self.gate().record_failure(*call, "error")

    def write_state(self, text):
        with open(self.state, "w", encoding="utf-8") as f:
            f.write(text)

    def read_state(self):
        with open(self.state, encoding="utf-8") as f:
            return f.read()


class TestPersistence(StateTestCase):
    def test_new_gate_remembers_failures(self):
        self.fail_calls(3)
        d = self.gate().check(*CALL)
        self.assertEqual(d.outcome, DENY)
        self.assertIn("pemutus sirkuit terbuka", d.reason)
        self.assertEqual(self.gate().check("call_api", {"url": "y"}).outcome, ALLOW)

    def test_two_failures_do_not_trip_yet(self):
        self.fail_calls(2)
        self.assertEqual(self.gate().check(*CALL).outcome, ALLOW)

    def test_success_resets_across_gates(self):
        self.fail_calls(2)
        self.gate().record_success(*CALL)
        self.fail_calls(2)
        self.assertEqual(self.gate().check(*CALL).outcome, ALLOW)

    def test_running_gate_sees_failures_of_another_one(self):
        running = self.gate()
        self.assertEqual(running.check(*CALL).outcome, ALLOW)
        self.fail_calls(3)
        self.assertEqual(running.check(*CALL).outcome, DENY)

    def test_reset_circuit_clears_the_file(self):
        self.fail_calls(3)
        self.gate().reset_circuit()
        self.assertEqual(self.gate().check(*CALL).outcome, ALLOW)

    def test_without_state_file_nothing_is_shared(self):
        for _ in range(3):
            Gate(policy()).record_failure(*CALL, "error")
        self.assertEqual(Gate(policy()).check(*CALL).outcome, ALLOW)
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_state_path_is_relative_to_policy_file(self):
        path = os.path.join(self.tmp.name, "policy.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(policy(circuit_breaker={"state_file": "state.json"}), f)
        Gate(path).record_failure(*CALL, "error")
        self.assertTrue(os.path.exists(self.state))

    def test_parallel_threads_lose_no_failure(self):
        threads = [threading.Thread(target=self.fail_calls, args=(10,)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(self.gate().record_failure(*CALL), 41)

    def test_parallel_processes_lose_no_failure(self):
        code = ("import sys; from agent_gate import Gate\n"
                "g = Gate({'rules': []}, state_file=sys.argv[1])\n"
                "for i in range(20): g.record_failure('call_api', {'url': 'x'})\n")
        processes = [subprocess.Popen([sys.executable, "-c", code, self.state], cwd=ROOT)
                     for _ in range(3)]
        for p in processes:
            self.assertEqual(p.wait(timeout=60), 0)
        self.assertEqual(self.gate().record_failure(*CALL), 61)


class TestSecrets(StateTestCase):
    def test_arguments_are_not_written_to_the_state(self):
        self.fail_calls(1, ("call_api", {"url": "https://private.example", "token": "secret-123"}))
        text = self.read_state()
        self.assertNotIn("private.example", text)
        self.assertNotIn("secret-123", text)

    def test_masked_arguments_do_not_influence_the_state(self):
        # a hash of a short password could be guessed, so it is left out entirely
        for token in ("a", "b", "c"):
            self.fail_calls(1, ("call_api", {"url": "x", "token": token}))
        self.assertEqual(self.gate().check("call_api", {"url": "x", "token": "d"}).outcome, DENY)


class TestFailClosed(StateTestCase):
    def assert_denied(self, gate=None):
        d = (gate or self.gate()).check("read_file", {"path": "a"})
        self.assertEqual(d.outcome, DENY)
        self.assertIn("status pemutus sirkuit", d.reason)

    def test_corrupt_state_means_deny(self):
        key = "a" * 64
        corrupt = {
            "empty file": "",
            "not JSON": "{oops",
            "cut off": '{"version": 1, "failures": {',
            "not an object": "[]",
            "unknown version": '{"version": 2, "failures": {}}',
            "version is not a number": '{"version": true, "failures": {}}',
            "failures missing": '{"version": 1}',
            "unknown key": '{"version": 1, "failures": {}, "extra": 1}',
            "failures not an object": '{"version": 1, "failures": []}',
            "key is not a hash": '{"version": 1, "failures": {"call_api": 1}}',
            "count is text": '{"version": 1, "failures": {"%s": "3"}}' % key,
            "count is zero": '{"version": 1, "failures": {"%s": 0}}' % key,
            "count is true": '{"version": 1, "failures": {"%s": true}}' % key,
            "duplicate key": '{"version": 1, "failures": {"%s": 3, "%s": 1}}' % (key, key),
            "nested too deep": "[" * 100000,
        }
        for name, text in corrupt.items():
            with self.subTest(name):
                self.write_state(text)
                self.assert_denied()
                self.assertEqual(self.read_state(), text)  # evidence stays

    def test_not_utf8_means_deny(self):
        with open(self.state, "wb") as f:
            f.write(b"\xff\xfe\x00")
        self.assert_denied()

    def test_state_is_a_folder_means_deny(self):
        os.mkdir(self.state)
        self.assert_denied()

    def test_missing_folder_means_deny(self):
        self.state = os.path.join(self.tmp.name, "missing", "state.json")
        self.assert_denied()

    def test_read_only_state_means_deny(self):
        # a failure could not be counted, so the breaker would never trip
        self.fail_calls(1)
        os.chmod(self.state, stat.S_IREAD)
        self.addCleanup(os.chmod, self.state, stat.S_IREAD | stat.S_IWRITE)
        if os.access(self.state, os.W_OK):
            self.skipTest("this user can write read-only files")
        self.assert_denied()

    def test_denial_is_written_to_the_audit_log(self):
        self.write_state("{oops")
        self.assert_denied(Gate(policy(), audit_log=self.log, state_file=self.state))
        with open(self.log, encoding="utf-8") as f:
            self.assertIn("status pemutus sirkuit", json.loads(f.readline())["reason"])

    def test_failure_that_could_not_be_saved_raises_and_is_audited(self):
        self.write_state("{oops")
        g = Gate(policy(), audit_log=self.log, state_file=self.state)
        with self.assertRaises(OSError):
            g.record_failure(*CALL, "slow")
        with open(self.log, encoding="utf-8") as f:
            line = json.loads(f.readline())
        self.assertEqual((line["kind"], line["failure_count"]), ("failure", None))

    def test_failure_that_could_not_be_saved_is_saved_later(self):
        g = self.gate()
        self.fail_calls(2)
        with mock.patch("agent_gate.breaker.open", side_effect=PermissionError("busy"), create=True):
            with self.assertRaises(OSError):
                g.record_failure(*CALL, "error")
        self.assertEqual(g.check(*CALL).outcome, DENY)
        self.assertEqual(self.gate().check(*CALL).outcome, DENY)

    def test_guarded_does_not_run_the_tool(self):
        self.write_state("{oops")
        called = []

        @guarded(self.gate())
        def read_file(path):
            called.append(path)

        with self.assertRaises(DeniedByGate):
            read_file("a")
        self.assertEqual(called, [])

    def test_guarded_returns_the_result_when_success_can_not_be_saved(self):
        # the tool did run: an error here would invite a second payment
        @guarded(self.gate())
        def pay(amount):
            self.write_state("{oops")
            return "paid"

        self.assertEqual(pay(5), "paid")
        with self.assertRaises(DeniedByGate):
            pay(5)

    def test_killed_between_write_and_truncate_leaves_a_valid_file(self):
        class Killed(io.BytesIO):
            def truncate(self, size=None):
                raise KeyboardInterrupt

        f = Killed()
        with self.assertRaises(KeyboardInterrupt):
            _save(f, {"a" * 64: 1, "b" * 64: 2}, 0)
        with self.assertRaises(KeyboardInterrupt):
            _save(f, {"b" * 64: 2}, len(f.getvalue()))
        self.assertEqual(_parse(f.getvalue()), {"b" * 64: 2})

    def test_reset_repairs_a_corrupt_state_and_keeps_the_old_file(self):
        self.write_state("{oops")
        self.gate().reset_circuit()
        self.assertEqual(self.gate().check(*CALL).outcome, ALLOW)
        with open(self.state + ".corrupt", encoding="utf-8") as f:
            self.assertEqual(f.read(), "{oops")

    def test_invalid_state_file_in_policy(self):
        for bad in ("", 5, ["state.json"]):
            with self.subTest(bad=bad), self.assertRaises(PolicyError):
                Gate(policy(circuit_breaker={"state_file": bad}))

    def test_empty_override_does_not_switch_the_state_off(self):
        with self.assertRaises(PolicyError):
            Gate(policy(circuit_breaker={"state_file": "state.json"}), state_file="")


class TestResetIsLogged(StateTestCase):
    def logged_gate(self):
        return Gate(policy(), audit_log=self.log, state_file=self.state)

    def read_log(self):
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_reset_is_a_line_in_the_chain(self):
        g = self.logged_gate()
        g.record_failure(*CALL, "error")
        g.reset_circuit()
        g.check(*CALL)
        lines = self.read_log()
        self.assertEqual([line["kind"] for line in lines], ["failure", "reset", "decision"])
        self.assertEqual(set(lines[1]), {"time", "kind", "prev_hash"})
        result = verify(self.log)
        self.assertEqual((result.status, result.chained), ("intact", 3))

    def test_removing_the_reset_line_is_detected(self):
        g = self.logged_gate()
        g.reset_circuit()
        g.check(*CALL)
        with open(self.log, encoding="utf-8") as f:
            lines = f.readlines()
        with open(self.log, "w", encoding="utf-8") as f:
            f.writelines(lines[1:])
        self.assertEqual(verify(self.log).status, "broken")

    def test_reset_of_a_gate_without_state_file_is_logged_too(self):
        Gate(policy(), audit_log=self.log).reset_circuit()
        self.assertEqual([line["kind"] for line in self.read_log()], ["reset"])

    def test_no_reset_without_a_record(self):
        self.fail_calls(3)
        os.mkdir(self.log)  # a folder: the log can't be written
        with self.assertRaises(OSError):
            self.logged_gate().reset_circuit()
        self.assertEqual(self.gate().check(*CALL).outcome, DENY)

    def test_reset_that_failed_is_logged_as_failed(self):
        self.fail_calls(3)
        g = self.logged_gate()
        with mock.patch("agent_gate.breaker.open", side_effect=PermissionError("busy"), create=True):
            with self.assertRaises(PermissionError):
                g.reset_circuit()
        lines = self.read_log()
        self.assertEqual([line["kind"] for line in lines], ["reset", "reset_failed"])
        self.assertIn("busy", lines[1]["error"])
        self.assertEqual(g.check(*CALL).outcome, DENY)


class TestStateCli(StateTestCase):
    def setUp(self):
        super().setUp()
        self.policy = self.write_policy("policy.json", circuit_breaker={"state_file": "state.json"})

    def write_policy(self, name, **overrides):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(policy(audit_log="audit.jsonl", **overrides), f)
        return path

    def run_cli(self, command, *argv, policy=None):
        return subprocess.run(
            [sys.executable, "-m", "agent_gate", command, "--policy", policy or self.policy, *argv],
            cwd=ROOT, capture_output=True, text=True, timeout=30)

    def record(self, result, **kw):
        return self.run_cli("record", "--tool", "call_api", "--args", '{"url": "x"}',
                            "--result", result, **kw)

    def check(self, *argv, **kw):
        return self.run_cli("check", "--tool", "call_api", "--args", '{"url": "x"}', *argv, **kw)

    def test_three_recorded_failures_deny_the_next_check(self):
        for count in (1, 2, 3):
            self.assertEqual(self.check().returncode, 0)
            r = self.record("failure")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(f"gagal {count} kali", r.stdout)
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("pemutus sirkuit terbuka", r.stdout)

    def test_recorded_error_goes_to_the_audit_log(self):
        r = self.run_cli("record", "--tool", "call_api", "--result", "failure", "--error", "HTTP 503")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.log, encoding="utf-8") as f:
            line = json.loads(f.readline())
        self.assertEqual(line["kind"], "failure")
        self.assertIn("HTTP 503", line["error"])

    def test_recorded_success_clears_the_count(self):
        for _ in range(3):
            self.record("failure")
        self.assertEqual(self.record("success").returncode, 0)
        self.assertEqual(self.check().returncode, 0)

    def test_reset_opens_the_way_again(self):
        for _ in range(3):
            self.record("failure")
        self.assertEqual(self.check().returncode, 1)
        r = self.run_cli("reset")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.check().returncode, 0)

    def test_reset_is_written_to_the_audit_log(self):
        self.record("failure")
        self.assertEqual(self.run_cli("reset").returncode, 0)
        with open(self.log, encoding="utf-8") as f:
            self.assertEqual([json.loads(line)["kind"] for line in f], ["failure", "reset"])
        self.assertEqual(verify(self.log).status, "intact")

    def test_reset_with_another_audit_log(self):
        other = os.path.join(self.tmp.name, "other.jsonl")
        r = self.run_cli("reset", "--audit", other)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(other, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["kind"], "reset")
        self.assertFalse(os.path.exists(self.log))

    def test_reset_that_can_not_be_logged_exits_3_and_changes_nothing(self):
        for _ in range(3):
            self.record("failure")
        folder = os.path.join(self.tmp.name, "folder")
        os.mkdir(folder)
        r = self.run_cli("reset", "--audit", folder)
        self.assertEqual((r.returncode, r.stdout), (3, ""))
        self.assertIn("reset gagal", r.stderr)
        self.assertEqual(self.check().returncode, 1)

    def test_corrupt_state_check_denies_and_record_exits_3(self):
        self.write_state("{oops")
        r = self.check()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("status pemutus sirkuit", r.stdout)
        r = self.record("failure")
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout, "")
        self.assertIn("galat", r.stderr)

    def test_record_and_reset_without_state_file_exit_3(self):
        # they would only change the memory of a process that is about to end
        memory_only = self.write_policy("memory.json")
        for r in (self.record("failure", policy=memory_only), self.run_cli("reset", policy=memory_only)):
            self.assertEqual(r.returncode, 3)
            self.assertIn("butuh file state", r.stderr)  # not just an argparse error

    def test_state_option_overrides_the_policy(self):
        other = os.path.join(self.tmp.name, "other.json")
        for _ in range(3):
            self.run_cli("record", "--tool", "call_api", "--args", '{"url": "x"}',
                         "--result", "failure", "--state", other)
        self.assertEqual(self.check("--state", other).returncode, 1)
        self.assertEqual(self.check().returncode, 0)

    def test_empty_state_option_exits_3(self):
        r = self.check("--state", "")
        self.assertEqual(r.returncode, 3)
        self.assertIn("'state_file' harus berupa path", r.stderr)

    def test_unknown_result_exits_3(self):
        r = self.record("maybe")
        self.assertEqual(r.returncode, 3)
        self.assertIn("maybe", r.stderr)


if __name__ == "__main__":
    unittest.main()
