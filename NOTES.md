# NOTES

## Status

v0.1.0, 2026-12-21. Works, tested, small. First project in the Lab series (build in public).

## Done

- `Gerbang(policy).periksa(tool, args) -> Keputusan(hasil, alasan)`; reasons in Bahasa Indonesia.
- Rules per tool: glob patterns, `jika_args` conditions, strictest match wins, default `tolak`.
- Numeric limits (`maks`, inclusive) with `jika_lebih`: `minta_persetujuan` or `tolak`; Rupiah formatting.
- Circuit breaker: N identical failures (same tool + same args) -> `tolak`; success resets; `reset_sirkuit()`.
- Append-only JSONL audit log: decisions, failures, human approvals; `sembunyikan_args` masks secrets.
- Fail closed: missing/non-numeric limit argument, unwritable audit log -> `tolak`.
- Strict policy loading: unknown keys, bad actions, bad limits -> `KebijakanError`.
- `@dijaga` decorator with optional human approver callback.
- CLI `python -m agent_gerbang periksa`, exit 0/1/2, and 3 for errors.
- 62 unittest tests, written before the code. Demo with captured output in `docs/demo.txt`.

## Left

- Persist circuit-breaker state (file or SQLite) so the CLI and restarts remember failures.
- Mask nested secret arguments, not only top-level ones.
- Tamper evidence for the audit log (hash chain: each line carries the hash of the previous one).
- Limits over time (e.g. max Rp 1.000.000 per day), not only per call.
- `pyproject.toml` for `pip install`; test on Python 3.9 to 3.12 (only 3.13 tested so far).
- Async tool functions in `@dijaga`.
- Adapters for real agent frameworks (MCP server wrapper, Claude tool use loop).

## Learned

- argparse exits with code 2 on any usage error. Here 2 means "ask a human", so a typo in a CLI call would have looked like a valid "needs approval" answer. Errors now exit 3. Exit codes are part of a safety API, not decoration.
- First-match-wins rule order is fragile: a broad `"*": izinkan` near the top would silently override a later `tolak`. Strictest-wins makes adding a rule never loosen the policy.
- A typo in a policy key (`"aski"`) would otherwise drop the rule's meaning without any error. For a safety config, unknown keys must be errors.
- "Identical failure" needs a stable key: `json.dumps([tool, args], sort_keys=True)`, so argument order does not matter.
- If the audit log can't be written, the honest answer is `tolak`: an action with no record is the thing this tool exists to prevent.
