# NOTES

## Status

v0.5.0, 2026-12-22. Works, tested, small. First project in the Lab series (build in public).

## v0.2.0: English rename (breaking change)

- Repo `agent-gerbang` -> `agent-gate`; package `agent_gerbang` -> `agent_gate`.
- All code names, test names, file names and comments in English. Old names removed, no aliases.
- API: `Gerbang` -> `Gate`, `periksa` -> `check`, `Keputusan(hasil, alasan)` -> `Decision(outcome, reason)`, `diizinkan` -> `allowed`, `kode_keluar` -> `exit_code`, `dijaga(persetujuan=)` -> `guarded(approver=)`, `catat_gagal/catat_sukses/catat_persetujuan` -> `record_failure/record_success/record_approval`, `reset_sirkuit` -> `reset_circuit`, `KebijakanError` -> `PolicyError`, `DiblokirGerbang/DitolakGerbang/PerluPersetujuan` -> `BlockedByGate/DeniedByGate/ApprovalRequired`, `format_angka` -> `format_number`.
- Policy format: `izinkan/tolak/minta_persetujuan` -> `allow/deny/ask`; keys `bawaan` -> `default`, `aturan` -> `rules`, `aksi` -> `action`, `alasan` -> `reason`, `batas` -> `limits`, `maks` -> `max`, `satuan` -> `unit`, `jika_lebih` -> `if_over`, `jika_args` -> `when_args`, `sembunyikan_args` -> `mask_args`, `pemutus_sirkuit.maks_gagal_identik` -> `circuit_breaker.max_identical_failures`, `keterangan` -> `note`.
- Audit log keys: `waktu/jenis/hasil/alasan/galat/gagal_ke/disetujui` -> `time/kind/outcome/reason/error/failure_count/approved`; kinds `keputusan/gagal/persetujuan` -> `decision/failure/approval`.
- CLI: `python -m agent_gate check ...`; printed outcome is now `ALLOW/DENY/ASK`. Exit codes unchanged (0/1/2/3).
- Unchanged: reasons, error messages and README in Bahasa Indonesia; Rupiah format; all behaviour (same 62 tests, renamed first, then code).

## Done

- `Gate(policy).check(tool, args) -> Decision(outcome, reason)`; reasons in Bahasa Indonesia.
- Rules per tool: glob patterns, `when_args` conditions, strictest match wins, default `deny`.
- Numeric limits (`max`, inclusive) with `if_over`: `ask` or `deny`; Rupiah formatting.
- Circuit breaker: N identical failures (same tool + same args) -> `deny`; success resets; `reset_circuit()`.
- Append-only JSONL audit log: decisions, failures, human approvals; `mask_args` masks secrets.
- Fail closed: missing/non-numeric limit argument, unwritable audit log -> `deny`.
- Strict policy loading: unknown keys, bad actions, bad limits -> `PolicyError`.
- `@guarded` decorator with optional human approver callback.
- CLI `python -m agent_gate check`, exit 0/1/2, and 3 for errors.
- Tamper evidence (v0.3.0, `agent_gate/chain.py`): each audit line has `prev_hash` = sha256 of the previous line's canonical JSON; `verify(path) -> VerifyResult`; CLI `python -m agent_gate verify <logfile>`, exit 0/1/3. Old logs are `unchained` (exit 0); new lines link to the last old line. Appends take a cross-process file lock.
- End of the chain (v0.4.0): `verify(path, head=...)` / `verify --head <hash>` needs a hash kept elsewhere to belong to some line of the log. Catches a cut-off end, an edited last line, a recomputed chain and stripped hashes. Exit 1 if it is missing, 3 if it is not a SHA-256 hash (also for `""`).
- Persistent circuit breaker (v0.4.0, `agent_gate/breaker.py`): opt-in `circuit_breaker.state_file` (or `Gate(state_file=)`, `--state`), a JSON file with sha256 call key -> count, under a cross-process lock (`agent_gate/filelock.py`, moved out of `chain.py`). Corrupt, empty, unreadable or read-only state -> `deny` for every call. CLI `record --result failure|success` and `reset`, exit 0/3.
- Example policy names what is allowed (v0.5.0): exact branches, exact tool names in `allow` rules, `pay` from Rp 1 with only `amount` and `recipient`. `tests/test_example_policy.py` loads the real file, and checks that the README shows the same one.
- Engine additions for that (v0.5.0): `limits.<arg>.min` (inclusive, below it always `deny`) and `only_args` (any other argument -> `deny`). Both optional; old policies load and decide as before.
- `mask_args` ignores letter case; amounts of 10**26 and more get a decision instead of an exception (v0.5.0).
- `reset` in the audit log (v0.5.0), from the API and the CLI: kind `reset`, written before the counts are cleared, so there is no reset without a record; `reset_failed` follows if clearing fails.
- 176 unittest tests, written before the code. Demo with captured output in `docs/demo.txt`.
- Claude Code `PreToolUse` hook as an example (27 Dec 2026, `examples/claude_code_hook.py`): `allow` stays silent so Claude Code's own rules still apply, and every error exits 2, because exit 1 would let the call through.

## Left

- Patterns for argument values (`feature/*`). Must be anchored and must not let `feature/x:main` through, so not plain glob.
- `check()` still raises instead of saying deny for a lone surrogate, mixed key types in a dict, or an int of more than 4300 digits. The tool does not run, but there is no audit line.
- Say who did a `reset` (only that it happened, and when, is recorded). Deleting the state file is a reset without any record.
- Let old failures expire: the state file only shrinks on success or reset.
- Mask nested secret arguments, not only top-level ones.
- Keep the head automatically somewhere the agent can not write, or use an HMAC key; today a human has to save it.
- Run the tests on macOS. The `fcntl` lock branch first ran on 25 Dec 2026, on Linux (Ubuntu in WSL2, Python 3.14): all 179 tests pass.
- Limits over time (e.g. max Rp 1.000.000 per day), not only per call.
- `pyproject.toml` for `pip install`; test on Python 3.9 to 3.12 (only 3.13 and 3.14 tested so far).
- Async tool functions in `@guarded`.
- Adapters for real agent frameworks (MCP server wrapper, Claude tool use loop).

## Learned

- argparse exits with code 2 on any usage error. Here 2 means "ask a human", so a typo in a CLI call would have looked like a valid "needs approval" answer. Errors now exit 3. Exit codes are part of a safety API, not decoration.
- First-match-wins rule order is fragile: a broad `"*": allow` near the top would silently override a later `deny`. With strictest-wins, adding a rule never loosens the outcome of a call that already matched a rule. (Corrected in v0.5.0: this used to say "never loosens the policy". A call that matched nothing got the default, and a new `allow` rule does open that.)
- A typo in a policy key (`"acton"`) would otherwise drop the rule's meaning without any error. For a safety config, unknown keys must be errors.
- "Identical failure" needs a stable key: `json.dumps([tool, args], sort_keys=True)`, so argument order does not matter.
- If the audit log can't be written, the honest answer is `deny`: an action with no record is the thing this tool exists to prevent.
- Renaming a public format breaks every existing policy file, so do it early (v0.x) and in one go, rather than carrying compatibility aliases.
- A plain hash chain protects every line except the last: an edited last line or a cut-off end still verifies. Whoever can write the file can also recompute the whole chain. It is evidence, not prevention; the head hash has to live somewhere else.
- A chain turns "append" into "read the last line, then append". Two CLI calls at once would link to the same line and look like tampering, so the read and the write need one lock across processes.
- `json.loads` silently keeps only the last of duplicate keys, so an added `"amount": 1` before the real one would not change a naive canonical hash. Duplicates are now part of the hash.
- Windows file locks are mandatory (they block readers), so the lock sits on one byte far past the content.
- A kept hash must be allowed to match an earlier line: the log grows after the hash was saved, and "the last line must match" would call every healthy log tampered.
- An empty value is not the same as no value: `--head ""` or `--state ""` (an unset shell variable) must be an error, or the check is skipped without a word.
- An empty state file must mean damage, not "new". That only works if creating the file can't be observed halfway, so the lock lives in a separate `.lock` file.
- `allow` everything plus `ask` for `main` is a ban list, even with default `deny`: the broad `allow` rule means the default is never reached. Every other spelling of `main` was open.
- Strictest-wins has a price: there is no "ask for every branch, except allow these two", because `ask` beats `allow`. Unlisted values have to fall through to the default.
- A rule that checks one argument says nothing about the others. `amount: 100000` passed the rupiah limit with `currency: USD` next to it.
- An example policy is code that people copy. It needs tests like the engine does.

## Hardest decision (v0.4.0)

What to write to disk for "the same call". The in-memory key is the raw tool and arguments, which would put masked secrets in a file. A plain hash is not enough: a short password can be guessed from it. So `mask_args` values are masked before hashing. The price: with a state file, calls that differ only in a masked argument count as the same call. Without a state file nothing changed.

Close second: a missing state file means "no failures yet", because a first run must work. So deleting the file equals a reset, and the breaker stops loops, not an attacker.

## What went wrong (v0.4.0)

Some CLI "exits 3" tests were already green in the red run: argparse exits 3 for an unknown option or subcommand as well, so they passed for the wrong reason. They now also check the error message. Lesson: look at which new tests do not fail in the red run, not only at the ones that do.

## Hardest decision (v0.5.0)

Exact branch names or patterns. `feature/*` is what people want, but glob also matches `feature/x:main`, which pushes to `main`. A safe pattern needs its own small language with its own holes. The example therefore lists exact names, which needs no engine change, and patterns wait in Left. The price: every new branch has to be added to the policy.

Close second: extra arguments. `only_args` is a new key and not strictly part of the two reported holes, but without it `force: true` and `currency: USD` stayed open, and banning those by name would be the same mistake again.

## What went wrong (v0.5.0)

- The hole was there since v0.1.0 with a green test suite. The tests tried `main` and `master`, exactly the two values the rule bans, and never asked what else gets through. They also used their own policy, never the example file.
- The first fix for huge numbers in `rupiah.py` stopped the crash but rounded silently: `abs()` on a `Decimal` uses the context precision too, and it ran outside the wider context. 10**30 + 1 was printed as 10**30. The first test used a round number, so it passed.
