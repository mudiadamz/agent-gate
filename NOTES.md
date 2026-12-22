# NOTES

## Status

v0.3.0, 2026-12-22. Works, tested, small. First project in the Lab series (build in public).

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
- 87 unittest tests, written before the code. Demo with captured output in `docs/demo.txt`.

## Left

- Persist circuit-breaker state (file or SQLite) so the CLI and restarts remember failures.
- Mask nested secret arguments, not only top-level ones.
- Protect the end of the chain: `verify --head <hash>` against a head kept elsewhere, or an HMAC key.
- Run the tests on Linux/macOS (the `fcntl` lock branch has only been written, not run).
- Limits over time (e.g. max Rp 1.000.000 per day), not only per call.
- `pyproject.toml` for `pip install`; test on Python 3.9 to 3.12 (only 3.13 tested so far).
- Async tool functions in `@guarded`.
- Adapters for real agent frameworks (MCP server wrapper, Claude tool use loop).

## Learned

- argparse exits with code 2 on any usage error. Here 2 means "ask a human", so a typo in a CLI call would have looked like a valid "needs approval" answer. Errors now exit 3. Exit codes are part of a safety API, not decoration.
- First-match-wins rule order is fragile: a broad `"*": allow` near the top would silently override a later `deny`. Strictest-wins makes adding a rule never loosen the policy.
- A typo in a policy key (`"acton"`) would otherwise drop the rule's meaning without any error. For a safety config, unknown keys must be errors.
- "Identical failure" needs a stable key: `json.dumps([tool, args], sort_keys=True)`, so argument order does not matter.
- If the audit log can't be written, the honest answer is `deny`: an action with no record is the thing this tool exists to prevent.
- Renaming a public format breaks every existing policy file, so do it early (v0.x) and in one go, rather than carrying compatibility aliases.
- A plain hash chain protects every line except the last: an edited last line or a cut-off end still verifies. Whoever can write the file can also recompute the whole chain. It is evidence, not prevention; the head hash has to live somewhere else.
- A chain turns "append" into "read the last line, then append". Two CLI calls at once would link to the same line and look like tampering, so the read and the write need one lock across processes.
- `json.loads` silently keeps only the last of duplicate keys, so an added `"amount": 1` before the real one would not change a naive canonical hash. Duplicates are now part of the hash.
- Windows file locks are mandatory (they block readers), so the lock sits on one byte far past the content.
