# simplug historical fix mapping

- Repo: simplug
- Branch: property-tests
- Base: origin/master
- Command: `/home/pwwang/github/simplug/.venv/bin/python -m pytest tests/property -p no:cacheprovider -o addopts="" -q`
- Test count: 4
- Commits: 10 total (4 mapped to tests, 6 unmapped)

## Tests

### `tests/property/test_property.py::test_zero_arg_and_self_signature_normalization`
- Nodeid: `tests/property/test_property.py::test_zero_arg_and_self_signature_normalization`
- Invariant: Hook spec and implementation signatures are compared as lists stripped of a leading self, so empty parameter lists register successfully and mismatches raise HookSignatureDifferentFromSpec rather than IndexError.
- Primary fix: `d633a1ec07a23985091ce6ac10f61c6b16aaf197`
- Pre-fix commit: `c3ced9015b620ddcb87ef412fb7c9faf412bc319`
- Pre-fix buggy behaviour the test should expose: `SimplugHooks._register` indexed `impl_params[0]` and `spec_params[0]` unconditionally, so hooks/implementations with no parameters raised IndexError during registration instead of registering or raising HookSignatureDifferentFromSpec.
- Related commits: `d633a1ec07a23985091ce6ac10f61c6b16aaf197`

### `tests/property/test_property.py::test_plugin_selector_for_single_and_try_single`
- Nodeid: `tests/property/test_property.py::test_plugin_selector_for_single_and_try_single`
- Invariant: The __plugin keyword is accepted exactly for SINGLE and TRY_SINGLE hooks, selects only the named plugin's result (returning None for absent plugins under TRY_SINGLE and raising ResultUnavailableError under SINGLE), is not passed to implementations, and is rejected with ValueError for other result modes.
- Primary fix: `b22ba1d0ad9407e0933e61813a2ca977a9edc027`
- Pre-fix commit: `911b5eedb484fd1704dca28d060643d7a72c30ab`
- Pre-fix buggy behaviour the test should expose: `SimplugHook.__call__` (sync and async) rejected `__plugin` for every result mode except SINGLE, raising ValueError for TRY_SINGLE instead of selecting the named plugin or returning None when absent.
- Related commits: `b22ba1d0ad9407e0933e61813a2ca977a9edc027`

### `tests/property/test_property.py::test_load_entrypoints_supports_legacy_entrypoints_api`
- Nodeid: `tests/property/test_property.py::test_load_entrypoints_supports_legacy_entrypoints_api`
- Invariant: load_entrypoints produces identical group-scoped and only-filtered plugin registrations whether importlib.metadata.entry_points accepts a group keyword or only the legacy no-argument mapping API.
- Primary fix: `3a2773e28d2195a4c54ffdde22bfd09568864c26`
- Pre-fix commit: `2528502555deaa9eef7a9e09cdfa017bae8630b9`
- Pre-fix buggy behaviour the test should expose: `load_entrypoints` called `metadata.entry_points(group=group)` unconditionally, so on python<3.10 entry-point APIs that only expose the no-argument mapping form it failed with TypeError instead of loading matching entry points.
- Related commits: `3a2773e28d2195a4c54ffdde22bfd09568864c26`

### `tests/property/test_property.py::test_context_only_is_always_boolean`
- Nodeid: `tests/property/test_property.py::test_context_only_is_always_boolean`
- Invariant: SimplugContext.only is always a bool: True for all-plain plugin selectors, False for all-prefixed or raw selectors, with mixed selectors raising SimplugException.
- Primary fix: `7273ac058ef2bf425b4028e6c8b5758f39074cb4`
- Pre-fix commit: `8c065fd1b504f595630f0ef86b8c692175a8be11`
- Pre-fix buggy behaviour the test should expose: `SimplugContext._check_plugins` fell off the end and returned None for all-prefixed or raw plugin selectors, leaving `SimplugContext.only` as None instead of bool False.
- Related commits: `7273ac058ef2bf425b4028e6c8b5758f39074cb4`

## All commits

| SHA | Date | Module | Subject | Test or reason |
| --- | --- | --- | --- | --- |
| `84d8cfa3b73645397a151d3bce1f53cf65cde51e` | 2026-04-15 | - | feat: add py.typed file for type hinting support (#1) | packaging typing marker only - no runtime change |
| `02d54d0f49b9bdc2e6953d2e8b7b50f85a883c8d` | 2026-04-15 | - | ci: fix checkout action version format | CI workflow config only |
| `72196060e874fbb1d8f571108784e17a4a933d8a` | 2026-04-15 | simplug/__init__.py | style: fix type annotation issues | typing/lint/style only - no runtime change |
| `52e259c9a8bf61d6af6cf820992255de591553e2` | 2026-01-16 | - | Fix Build Docs workflow by updating pymdown-extensions to >=9.0 | docs only |
| `7273ac058ef2bf425b4028e6c8b5758f39074cb4` | 2024-03-13 | simplug/__init__.py | style: fix mypy issues | `tests/property/test_property.py::test_context_only_is_always_boolean` |
| `a006c3a93abea0cd3225ec48d0090b867af2c030` | 2023-04-11 | - | 💚 Fix CI config | CI workflow config only |
| `3a2773e28d2195a4c54ffdde22bfd09568864c26` | 2023-04-11 | simplug/__init__.py | 🐛 Fix fetching entry points for python<3.10 | `tests/property/test_property.py::test_load_entrypoints_supports_legacy_entrypoints_api` |
| `b22ba1d0ad9407e0933e61813a2ca977a9edc027` | 2022-12-08 | simplug/__init__.py | 🚑 Fix __plugin arg with SimplugResult.TRY_SINGLE | `tests/property/test_property.py::test_plugin_selector_for_single_and_try_single` |
| `d633a1ec07a23985091ce6ac10f61c6b16aaf197` | 2022-10-25 | simplug/__init__.py | [0.1.1] Fix when no args for hooks | `tests/property/test_property.py::test_zero_arg_and_self_signature_normalization` |
| `15a8c15b6bf1f97b67cdb6b3c72c4ea77052b2bd` | 2020-10-20 | simplug/__init__.py | Fix linting | lint comments only - no runtime change |

## Pre-fix verification (parent run)

Each test's `pre_fix_commit` was checked out in a temporary git worktree, `tests/property/` was copied there, and the test was run with the repository venv (`PYTHONPATH=<worktree>`). "failed" = an assertion failed on pre-fix code; "errored" = collection/import error because a symbol or API used by the test did not exist yet at the pre-fix commit. Raw results: `tests/property/verification.json`.

| test nodeid | pre-fix commit | result at pre-fix | observed |
|---|---|---|---|
| `tests/property/test_property.py::test_zero_arg_and_self_signature_normalization` | `c3ced9015b620ddcb87ef412fb7c9faf412bc319` | errored at pre-fix | 1 error in 0.16s |
| `tests/property/test_property.py::test_plugin_selector_for_single_and_try_single` | `911b5eedb484fd1704dca28d060643d7a72c30ab` | errored at pre-fix | 1 error in 0.10s |
| `tests/property/test_property.py::test_load_entrypoints_supports_legacy_entrypoints_api` | `2528502555deaa9eef7a9e09cdfa017bae8630b9` | failed (assertion) at pre-fix | 1 failed in 4.95s |
| `tests/property/test_property.py::test_context_only_is_always_boolean` | `8c065fd1b504f595630f0ef86b8c692175a8be11` | failed (assertion) at pre-fix | 1 failed in 4.37s |

Summary: 4 mapped tests; errored: 2, failed (assertion): 2.
