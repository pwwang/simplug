# Implicit invariants — `simplug`

Scope: `simplug` plugin registry and hook invocation. Hook order and registry sorting underpin every plugin in pipen; late registration is flagged for optimization/caching.

Status legend: **proven** = step-by-step argument from cited lines (plus tests where noted); **argued-only** = argued from cited lines and/or a bounded hypothesis search, not a proof; **counterexample found** = minimized failing case saved as an `xfail` test in `tests/test_invariants.py`; **unverified** = not established.

| ID | Invariant | Location | Status | Opt-relevant | Evidence |
|----|-----------|----------|--------|--------------|----------|
| INV-1 | Hook implementations are called in ascending plugin priority order, including plugins registered after the first hook call | `simplug/__init__.py:948-956, 1113-1132` | counterexample found | YES — any cache of hook call order or compiled call list must invalidate on register() | Argument: `_sort_registry` sorts `orderedkeys` once and sets `_registry_sorted = True` (948-956); `register` (`1113-1132`) adds via `hooks._register` (946) but never resets `_registry_sorted`. In the reproducer P1 priority 10, P2 priority 1 → first call `['p2','p1']`; register P3 priority 0 → next call `['p2','p1','p3']` instead of `['p3','p2','p1']`. Minimized `xfail` test `test_register_after_first_call_keeps_priority_order`. |
| INV-2 | Before any late registration, sorting is stable: equal priorities keep registration order; sorting is idempotent | `simplug/__init__.py:948-956; Priority definition 298-301` | proven | YES — order matters for SINGLE/ALL_FIRST/ALL_LAST result modes | Argument: `sorted` in Python is stable; the registry dict preserves insertion order; `_registry_sorted` guard makes subsequent sorts no-ops (950-951). Priority tuple `(priority, batch_index)` (299-301) places explicit-priority plugins before no-priority ones at the same numeric priority (tuple length differs but ints compare, then batch index). Passing test `test_sort_registry_stable`. |
| INV-3 | `Simplug(project)` returns the same object for the same project name | `simplug/__init__.py:1060-1081` | proven | No | Argument: `__new__` caches in `cls.PROJECTS[project]` (1067-1073); `__init__` returns early when `_inited` is set (1076-1077). Passing test `test_singleton_per_project`. |
| INV-4 | A plugin implementation's parameter names must exactly match the hook spec (after stripping a leading `self`), otherwise registration raises `HookSignatureDifferentFromSpec` | `simplug/__init__.py:888-913` | proven | No | Argument: `_register` computes parameter-name lists via `inspect.signature` (900-901), strips first `self` (903-906), compares lists (908-913). Existing `tests/test_simplug.py` covers signature errors; deterministic test `test_hook_signature_mismatch_rejected` added. |
| INV-5 | `SimplugContext` restores the previous registry object and enabled flags on exit, including when the body raises | `simplug/__init__.py:985-1043` | argued-only | No | Argument: `__init__` snapshots `orig_registry` and statuses (989-992); `__exit__` reassigns the registry and resets statuses (1040-1043). Consequence: plugins registered inside the context are dropped on exit (the whole registry object is restored) and statuses of plugins added inside are not tracked — argued as intended snapshot semantics. Not tested against exception paths here. |
| INV-6 | `_prepare_plugin_args`'s cached instantiation check (`plugin._instance_check`) depends only on `__init__` identity | `simplug/__init__.py:465-505` | argued-only | YES — class-instantiation cache key; a cache keyed only on `__init__` ignores `__new__`/metaclass `__call__` and signature changes | Argument: cache key is `(init, bool)` where `init = getattr(self_obj, '__init__', None)` (474-475) and validity is `inspect.signature(self_obj)` (478). `inspect.signature(cls)` can reflect `__new__`/metaclass `__call__`, not only `__init__`; replacing those on a registered class would leave a stale cached boolean. Low practical risk, flagged for optimization. |

## Details
### INV-1
- Invariant: Hook implementations are called in ascending plugin priority order, including plugins registered after the first hook call
- Location: `simplug/__init__.py:948-956, 1113-1132`
- Status: **counterexample found**
- Optimization relevance: YES — any cache of hook call order or compiled call list must invalidate on register()
- Evidence: Argument: `_sort_registry` sorts `orderedkeys` once and sets `_registry_sorted = True` (948-956); `register` (`1113-1132`) adds via `hooks._register` (946) but never resets `_registry_sorted`. In the reproducer P1 priority 10, P2 priority 1 → first call `['p2','p1']`; register P3 priority 0 → next call `['p2','p1','p3']` instead of `['p3','p2','p1']`. Minimized `xfail` test `test_register_after_first_call_keeps_priority_order`.

### INV-2
- Invariant: Before any late registration, sorting is stable: equal priorities keep registration order; sorting is idempotent
- Location: `simplug/__init__.py:948-956; Priority definition 298-301`
- Status: **proven**
- Optimization relevance: YES — order matters for SINGLE/ALL_FIRST/ALL_LAST result modes
- Evidence: Argument: `sorted` in Python is stable; the registry dict preserves insertion order; `_registry_sorted` guard makes subsequent sorts no-ops (950-951). Priority tuple `(priority, batch_index)` (299-301) places explicit-priority plugins before no-priority ones at the same numeric priority (tuple length differs but ints compare, then batch index). Passing test `test_sort_registry_stable`.

### INV-3
- Invariant: `Simplug(project)` returns the same object for the same project name
- Location: `simplug/__init__.py:1060-1081`
- Status: **proven**
- Optimization relevance: No
- Evidence: Argument: `__new__` caches in `cls.PROJECTS[project]` (1067-1073); `__init__` returns early when `_inited` is set (1076-1077). Passing test `test_singleton_per_project`.

### INV-4
- Invariant: A plugin implementation's parameter names must exactly match the hook spec (after stripping a leading `self`), otherwise registration raises `HookSignatureDifferentFromSpec`
- Location: `simplug/__init__.py:888-913`
- Status: **proven**
- Optimization relevance: No
- Evidence: Argument: `_register` computes parameter-name lists via `inspect.signature` (900-901), strips first `self` (903-906), compares lists (908-913). Existing `tests/test_simplug.py` covers signature errors; deterministic test `test_hook_signature_mismatch_rejected` added.

### INV-5
- Invariant: `SimplugContext` restores the previous registry object and enabled flags on exit, including when the body raises
- Location: `simplug/__init__.py:985-1043`
- Status: **argued-only**
- Optimization relevance: No
- Evidence: Argument: `__init__` snapshots `orig_registry` and statuses (989-992); `__exit__` reassigns the registry and resets statuses (1040-1043). Consequence: plugins registered inside the context are dropped on exit (the whole registry object is restored) and statuses of plugins added inside are not tracked — argued as intended snapshot semantics. Not tested against exception paths here.

### INV-6
- Invariant: `_prepare_plugin_args`'s cached instantiation check (`plugin._instance_check`) depends only on `__init__` identity
- Location: `simplug/__init__.py:465-505`
- Status: **argued-only**
- Optimization relevance: YES — class-instantiation cache key; a cache keyed only on `__init__` ignores `__new__`/metaclass `__call__` and signature changes
- Evidence: Argument: cache key is `(init, bool)` where `init = getattr(self_obj, '__init__', None)` (474-475) and validity is `inspect.signature(self_obj)` (478). `inspect.signature(cls)` can reflect `__new__`/metaclass `__call__`, not only `__init__`; replacing those on a registered class would leave a stale cached boolean. Low practical risk, flagged for optimization.
