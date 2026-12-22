import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

from agent_gate import Gate, verify
from tests.helpers import policy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENESIS = "0" * 64


def expected_hash(obj):
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ChainTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "audit.jsonl")

    def write_calls(self, count):
        gate = Gate(policy(), audit_log=self.log)
        for i in range(count):
            gate.check("pay", {"amount": 50000 + i, "note": "kopi \u2615"})

    def read_raw(self):
        with open(self.log, encoding="utf-8", newline="") as f:
            return f.read().splitlines(keepends=True)

    def write_raw(self, lines):
        with open(self.log, "w", encoding="utf-8", newline="") as f:
            f.write("".join(lines))

    def objects(self):
        return [json.loads(line) for line in self.read_raw()]


class TestWriting(ChainTestCase):
    def test_each_line_carries_hash_of_previous_line(self):
        self.write_calls(3)
        lines = self.objects()
        self.assertEqual(lines[0]["prev_hash"], GENESIS)
        self.assertEqual(lines[1]["prev_hash"], expected_hash(lines[0]))
        self.assertEqual(lines[2]["prev_hash"], expected_hash(lines[1]))

    def test_chain_continues_with_a_new_gate(self):
        self.write_calls(2)
        self.write_calls(2)
        result = verify(self.log)
        self.assertEqual((result.status, result.chained), ("intact", 4))

    def test_last_line_longer_than_one_read_block(self):
        gate = Gate(policy(), audit_log=self.log)
        for _ in range(3):
            gate.check("read_file", {"path": "x" * 20000})
        self.assertEqual(verify(self.log).status, "intact")

    def test_partial_last_line_is_not_glued_to_the_next_one(self):
        self.write_calls(1)
        with open(self.log, "a", encoding="utf-8") as f:
            f.write('{"time": "cut o')
        self.write_calls(1)
        self.assertEqual(len(self.read_raw()), 3)
        result = verify(self.log)
        self.assertEqual((result.status, result.line), ("broken", 2))

    def test_gates_in_parallel_threads_keep_one_chain(self):
        threads = [threading.Thread(target=self.write_calls, args=(10,)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        result = verify(self.log)
        self.assertEqual((result.status, result.chained), ("intact", 40), result.reason)

    def test_parallel_processes_keep_one_chain(self):
        code = ("import sys; from agent_gate import Gate\n"
                "g = Gate({'rules': []}, audit_log=sys.argv[1])\n"
                "for i in range(20): g.check('x', {'i': i})\n")
        processes = [subprocess.Popen([sys.executable, "-c", code, self.log], cwd=ROOT)
                     for _ in range(3)]
        for p in processes:
            self.assertEqual(p.wait(timeout=60), 0)
        result = verify(self.log)
        self.assertEqual((result.status, result.chained), ("intact", 60), result.reason)


class TestVerify(ChainTestCase):
    def assert_broken_at(self, line):
        result = verify(self.log)
        self.assertEqual((result.status, result.line), ("broken", line), result.reason)
        self.assertFalse(result.ok)
        self.assertIn(f"baris {line}", result.reason)

    def test_intact_chain_reports_head(self):
        self.write_calls(3)
        result = verify(self.log)
        self.assertTrue(result.ok)
        self.assertEqual((result.chained, result.unchained, result.line), (3, 0, None))
        self.assertEqual(result.head, expected_hash(self.objects()[-1]))

    def test_edited_line_breaks_the_next_link(self):
        self.write_calls(4)
        lines = self.read_raw()
        lines[1] = lines[1].replace("50001", "10001")
        self.write_raw(lines)
        self.assert_broken_at(3)
        self.assertIn("baris 2", verify(self.log).reason)

    def test_deleted_middle_line(self):
        self.write_calls(4)
        lines = self.read_raw()
        del lines[1]
        self.write_raw(lines)
        self.assert_broken_at(2)

    def test_deleted_first_line(self):
        self.write_calls(3)
        self.write_raw(self.read_raw()[1:])
        self.assert_broken_at(1)

    def test_swapped_lines(self):
        self.write_calls(4)
        lines = self.read_raw()
        lines[1], lines[2] = lines[2], lines[1]
        self.write_raw(lines)
        self.assert_broken_at(2)

    def test_inserted_line_without_hash(self):
        self.write_calls(3)
        lines = self.read_raw()
        lines.insert(2, '{"kind": "approval", "approved": true}\n')
        self.write_raw(lines)
        self.assert_broken_at(3)

    def test_line_that_is_not_json(self):
        self.write_calls(3)
        lines = self.read_raw()
        lines[1] = "garbage\n"
        self.write_raw(lines)
        self.assert_broken_at(2)

    def test_added_duplicate_key_is_detected(self):
        # json.loads keeps only the last duplicate, which would hide the first
        self.write_calls(3)
        lines = self.read_raw()
        lines[1] = lines[1].replace('"amount": 50001', '"amount": 1, "amount": 50001')
        self.write_raw(lines)
        self.assert_broken_at(3)

    def test_key_order_and_spacing_do_not_matter(self):
        self.write_calls(3)
        lines = [json.dumps(o, sort_keys=True, indent=None, separators=(" ,", " : ")) + "\r\n"
                 for o in self.objects()]
        self.write_raw(lines)
        self.assertEqual(verify(self.log).status, "intact")

    def test_empty_log_is_intact(self):
        self.write_raw([])
        result = verify(self.log)
        self.assertEqual((result.status, result.chained, result.head), ("intact", 0, None))

    def test_missing_log_raises(self):
        with self.assertRaises(OSError):
            verify(self.log)


class TestOldLogs(ChainTestCase):
    OLD = ['{"kind": "decision", "tool": "a"}\n', '{"kind": "decision", "tool": "b"}\n']

    def test_old_log_is_unchained_not_broken(self):
        self.write_raw(self.OLD)
        result = verify(self.log)
        self.assertTrue(result.ok)
        self.assertEqual((result.status, result.unchained, result.chained), ("unchained", 2, 0))

    def test_chain_starts_from_last_old_line(self):
        self.write_raw(self.OLD)
        self.write_calls(2)
        result = verify(self.log)
        self.assertEqual((result.status, result.unchained, result.chained), ("intact", 2, 2))
        self.assertEqual(self.objects()[2]["prev_hash"], expected_hash(json.loads(self.OLD[1])))

    def test_editing_last_old_line_is_detected(self):
        self.write_raw(self.OLD)
        self.write_calls(1)
        lines = self.read_raw()
        lines[1] = lines[1].replace('"b"', '"c"')
        self.write_raw(lines)
        result = verify(self.log)
        self.assertEqual((result.status, result.line), ("broken", 3))


class TestKeptHead(ChainTestCase):
    """verify(path, head=...): the caller kept the last hash somewhere else."""

    def kept_head(self, count=3):
        self.write_calls(count)
        return verify(self.log).head

    def assert_head_missing(self, head, last_line):
        result = verify(self.log, head=head)
        self.assertEqual((result.status, result.line), ("broken", last_line), result.reason)
        self.assertFalse(result.ok)
        self.assertIn("hash simpanan", result.reason)
        self.assertIsNone(result.head_line)

    def test_unchanged_log_matches_on_the_last_line(self):
        head = self.kept_head()
        result = verify(self.log, head=head)
        self.assertEqual((result.status, result.head_line, result.after_head), ("intact", 3, 0))

    def test_cut_off_last_line(self):
        head = self.kept_head()
        self.write_raw(self.read_raw()[:-1])
        self.assertTrue(verify(self.log).ok)  # invisible without the kept hash
        self.assert_head_missing(head, 2)

    def test_edited_last_line(self):
        head = self.kept_head()
        lines = self.read_raw()
        lines[-1] = lines[-1].replace("50002", "10002")
        self.write_raw(lines)
        self.assertTrue(verify(self.log).ok)
        self.assert_head_missing(head, 3)

    def test_everything_cut_off(self):
        head = self.kept_head()
        self.write_raw([])
        self.assert_head_missing(head, None)

    def test_log_that_grew_since_is_intact(self):
        head = self.kept_head()
        self.write_calls(2)
        result = verify(self.log, head=head)
        self.assertEqual((result.status, result.head_line, result.after_head), ("intact", 3, 2))

    def test_recomputed_chain(self):
        head = self.kept_head()
        objects = self.objects()
        objects[0]["outcome"] = "deny"
        for previous, current in zip(objects, objects[1:]):
            current["prev_hash"] = expected_hash(previous)
        self.write_raw([json.dumps(o) + "\n" for o in objects])
        self.assertTrue(verify(self.log).ok)
        self.assert_head_missing(head, 3)

    def test_chain_with_all_hashes_stripped(self):
        head = self.kept_head()
        objects = self.objects()
        for o in objects:
            del o["prev_hash"]
        self.write_raw([json.dumps(o) + "\n" for o in objects])
        self.assert_head_missing(head, 3)

    def test_broken_link_is_reported_before_the_head(self):
        head = self.kept_head(4)
        lines = self.read_raw()
        del lines[1]
        self.write_raw(lines)
        result = verify(self.log, head=head)
        self.assertEqual((result.status, result.line), ("broken", 2))
        self.assertIn("rantai putus", result.reason)

    def test_old_log_stays_unchained_when_the_head_matches(self):
        self.write_raw(TestOldLogs.OLD)
        result = verify(self.log, head=verify(self.log).head)
        self.assertEqual((result.status, result.head_line), ("unchained", 2))

    def test_case_and_surrounding_space_do_not_matter(self):
        head = self.kept_head()
        self.assertTrue(verify(self.log, head=f" {head.upper()}\n").ok)

    def test_malformed_hash_is_an_error_not_a_broken_log(self):
        head = self.kept_head()
        for bad in ("", "abc", head[:-1], head + "0", "g" * 64):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify(self.log, head=bad)


class TestVerifyCli(ChainTestCase):
    def run_verify(self, *argv):
        return subprocess.run([sys.executable, "-m", "agent_gate", "verify", *argv],
                              cwd=ROOT, capture_output=True, text=True, timeout=30)

    def test_intact_exits_0(self):
        self.write_calls(3)
        r = self.run_verify(self.log)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("UTUH"))
        self.assertIn(verify(self.log).head, r.stdout)

    def test_broken_exits_1_and_names_the_line(self):
        self.write_calls(3)
        lines = self.read_raw()
        lines[1] = lines[1].replace("50001", "10001")
        self.write_raw(lines)
        r = self.run_verify(self.log)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(r.stdout.startswith("RUSAK"))
        self.assertIn("baris 3", r.stdout)

    def test_old_log_exits_0_and_says_unchained(self):
        self.write_raw(TestOldLogs.OLD)
        r = self.run_verify(self.log)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("TANPA RANTAI"))

    def test_missing_file_exits_3(self):
        r = self.run_verify(self.log)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout, "")
        self.assertIn("galat", r.stderr)

    def test_missing_argument_exits_3(self):
        self.assertEqual(self.run_verify().returncode, 3)

    def test_kept_head_on_the_last_line_exits_0(self):
        self.write_calls(3)
        r = self.run_verify(self.log, "--head", verify(self.log).head)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("UTUH"))
        self.assertIn("hash simpanan cocok di baris 3", r.stdout)

    def test_kept_head_says_how_many_lines_came_later(self):
        self.write_calls(3)
        head = verify(self.log).head
        self.write_calls(2)
        r = self.run_verify(self.log, "--head", head)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hash simpanan cocok di baris 3", r.stdout)
        self.assertIn("2 baris sesudahnya", r.stdout)

    def test_cut_off_log_with_kept_head_exits_1(self):
        self.write_calls(3)
        head = verify(self.log).head
        self.write_raw(self.read_raw()[:-1])
        r = self.run_verify(self.log, "--head", head)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(r.stdout.startswith("RUSAK"))
        self.assertIn("baris 2", r.stdout)

    def test_malformed_or_empty_head_exits_3(self):
        # an unset shell variable gives "": that must not skip the comparison
        self.write_calls(1)
        for bad in ("", "abc"):
            with self.subTest(bad=bad):
                r = self.run_verify(self.log, "--head", bad)
                self.assertEqual(r.returncode, 3)
                self.assertEqual(r.stdout, "")
                self.assertIn("64 digit", r.stderr)  # not just an argparse error


if __name__ == "__main__":
    unittest.main()
