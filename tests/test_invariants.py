import warnings
import pytest
from simplug import Simplug, SimplugResult, HookSignatureDifferentFromSpec


def _make_hook_system(project):
    sm = Simplug(project)

    @sm.spec(result=SimplugResult.ALL)
    def myhook():
        pass

    return sm


def test_singleton_per_project():
    assert Simplug("inv_singleton_proj") is Simplug("inv_singleton_proj")


def test_sort_registry_stable():
    sm = _make_hook_system("inv_stable_proj")

    class A:
        name, priority = "a", 5
        @sm.impl
        def myhook(self): return "a"

    class B:
        name, priority = "b", 5
        @sm.impl
        def myhook(self): return "b"

    class C:
        name, priority = "c", 1
        @sm.impl
        def myhook(self): return "c"

    sm.register(A(), B(), C())
    assert sm.hooks.myhook() == ["c", "a", "b"]
    assert sm.hooks.myhook() == ["c", "a", "b"]


def test_hook_signature_mismatch_rejected():
    sm = Simplug("inv_sig_proj")

    @sm.spec
    def somehook(x):
        pass

    class Bad:
        name = "bad"
        @sm.impl
        def somehook(self, y):
            pass

    with pytest.raises(HookSignatureDifferentFromSpec):
        sm.register(Bad())


@pytest.mark.xfail(strict=True, reason=(
    "Simplug.register() does not reset hooks._registry_sorted, so a plugin "
    "registered after the first hook call is appended last instead of being "
    "re-sorted by priority (simplug/__init__.py:948-956, 1113-1132)."
))
def test_register_after_first_call_keeps_priority_order():
    sm = _make_hook_system("inv_late_proj")

    class P1:
        name, priority = "p1", 10
        @sm.impl
        def myhook(self): return "p1"

    class P2:
        name, priority = "p2", 1
        @sm.impl
        def myhook(self): return "p2"

    class P3:
        name, priority = "p3", 0
        @sm.impl
        def myhook(self): return "p3"

    sm.register(P1(), P2())
    assert sm.hooks.myhook() == ["p2", "p1"]
    sm.register(P3())
    assert sm.hooks.myhook() == ["p3", "p2", "p1"]
