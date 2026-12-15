# simplug property tests

Property-based tests encoding general invariants restored by historical simplug bug fixes.

Run from the repository root:

```bash
/home/pwwang/github/simplug/.venv/bin/python -m pytest tests/property -p no:cacheprovider -o addopts="" -q
```

The suite uses pytest + Hypothesis. Every property uses
`@settings(max_examples=50, deadline=None, database=None)` with rich generated
inputs (unicode/dash/empty-ish keys, mixed values, legacy vs modern entrypoint
APIs, sync and async hooks). Tests keep each `Simplug` project isolated so they
are offline, deterministic, order-independent, and run quickly; see `mapping.json` and `MAPPING.md` for the commit-to-test mapping.
