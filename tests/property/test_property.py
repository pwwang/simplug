"""Property tests derived from historical simplug bug fixes."""

import asyncio
import importlib.metadata
import itertools

import pytest
from hypothesis import given, settings, strategies as st

import simplug as splug

_SAFE_CHARS = ["a", "b", "Z", "0", "_", "π", "中", " "]
_CONTEXT_TEXT = st.text(alphabet=st.sampled_from(_SAFE_CHARS), max_size=5)
_VALUE = st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=5))
_SNOWMAN = "☃"
_NAME_SUFFIXES = ["", "-x", " x", "_y", "π", "中", "☃", "-", " "]

_COUNTER = itertools.count()


@st.composite
def _plugin_name_list(draw, max_size=3):
    """Unique plugin names with rich characters and unique diot attribute
    transforms (the leading p<index> keeps transformed keys disjoint)."""
    count = draw(st.integers(min_value=0, max_value=max_size))
    names = []
    for i in range(count):
        suffix = draw(st.sampled_from(_NAME_SUFFIXES))
        names.append(f"p{i}{suffix}")
    if names and draw(st.booleans()):
        names[0] = ""
    return names


def _new_simplug(prefix):
    return splug.Simplug(f"property_{prefix}_{next(_COUNTER)}")


@st.composite
def _param_lists(draw):
    indices = draw(st.lists(st.integers(0, 9), max_size=3, unique=True))
    has_self = draw(st.booleans())
    params = ["self"] if has_self else []
    params += [f"p{i}" for i in indices]
    return params


def _make_hook_fn(params, return_value):
    source = f"def hook({', '.join(params)}):\n    return _ret\n"
    namespace = {"_ret": return_value}
    exec(source, namespace)
    return namespace["hook"]


def _normalized(params):
    return params[1:] if params and params[0] == "self" else params


def _check_signature_case(spec_params, impl_params):
    slg = _new_simplug("signature")
    spec_fn = _make_hook_fn(spec_params, None)
    slg.spec(spec_fn, result=splug.SimplugResult.ALL)
    sentinel = object()
    impl_fn = _make_hook_fn(impl_params, sentinel)

    class Plugin:
        name = "plugin0"

    Plugin.hook = slg.impl(impl_fn)
    plugin = Plugin()

    norm_spec = _normalized(spec_params)
    norm_impl = _normalized(impl_params)
    if norm_spec != norm_impl:
        with pytest.raises(splug.HookSignatureDifferentFromSpec):
            slg.register(plugin)
        return

    slg.register(plugin)
    args = list(range(len(norm_spec)))
    assert slg.hooks.hook(*args) == [sentinel]


@settings(max_examples=50, deadline=None, database=None)
@given(spec_params=_param_lists(), impl_params=_param_lists())
def test_zero_arg_and_self_signature_normalization(spec_params, impl_params):
    """Signature matching treats empty and leading-`self` parameter lists as
    normalized lists, registering empty-arg hooks and raising the documented
    signature error (never IndexError) on mismatch."""
    _check_signature_case(spec_params, impl_params)
    _check_signature_case([], [])
    _check_signature_case(["self"], [])
    _check_signature_case([], ["self"])


def _make_spec(slg, result, is_async):
    if is_async:
        async def hook(arg, flag=None):
            return None
    else:
        def hook(arg, flag=None):
            return None
    slg.spec(hook, result=result)


def _make_plugin(slg, plugin_name, value, seen, is_async):
    if is_async:
        async def hook(arg, flag=None):
            seen.append(flag)
            return value
    else:
        def hook(arg, flag=None):
            seen.append(flag)
            return value
    impl = slg.impl(hook)
    plugin = type("Plugin", (), {"name": plugin_name})()
    plugin.hook = impl
    return plugin


def _invoke(slg, kwargs, is_async):
    if is_async:
        return asyncio.run(slg.hooks.hook(0, **kwargs))
    return slg.hooks.hook(0, **kwargs)


@settings(max_examples=50, deadline=None, database=None)
@given(data=st.data())
def test_plugin_selector_for_single_and_try_single(data):
    """`__plugin` is accepted only for SINGLE/TRY_SINGLE hooks: it selects the
    named plugin's result, returns None for absent plugins under TRY_SINGLE,
    raises ResultUnavailableError under SINGLE, is not forwarded to impls, and
    is rejected with ValueError for other result modes."""
    names = data.draw(_plugin_name_list(max_size=3))
    values = data.draw(
        st.lists(_VALUE, min_size=len(names), max_size=len(names))
    )
    if names and data.draw(st.booleans()):
        target = data.draw(st.sampled_from(names))
        target_present = True
    else:
        target = _SNOWMAN + data.draw(st.text(alphabet=st.sampled_from(_SAFE_CHARS), max_size=3))
        target_present = False
    marker = data.draw(_VALUE)
    mode_name = data.draw(st.sampled_from(["SINGLE", "TRY_SINGLE"]))
    values_by_name = dict(zip(names, values))

    for is_async in (False, True):
        mode = getattr(splug.SimplugResult, mode_name)
        slg = _new_simplug("selector")
        _make_spec(slg, mode, is_async)
        seen = []
        plugins = [
            _make_plugin(slg, n, v, seen, is_async)
            for n, v in zip(names, values)
        ]
        if plugins:
            slg.register(*plugins)

        kwargs = {"flag": marker, "__plugin": target}
        if target_present:
            assert _invoke(slg, kwargs, is_async) == values_by_name[target]
            assert seen == [marker]
        elif mode_name == "TRY_SINGLE":
            assert _invoke(slg, kwargs, is_async) is None
            assert seen == []
        else:
            with pytest.raises(splug.ResultUnavailableError):
                _invoke(slg, kwargs, is_async)
            assert seen == []

        # Non-single result modes must reject __plugin before executing anything.
        slg_reject = _new_simplug("selector_reject")
        _make_spec(slg_reject, getattr(splug.SimplugResult, "ALL"), is_async)
        seen_reject = []
        slg_reject.register(
            _make_plugin(slg_reject, "p0", 1, seen_reject, is_async)
        )
        with pytest.raises(ValueError):
            _invoke(slg_reject, {"__plugin": "p0"}, is_async)
        assert seen_reject == []
        assert _invoke(slg_reject, {}, is_async) == [1]


class _FakeEntryPoint:
    def __init__(self, name, group, value, slg):
        self.name = name
        self.group = group
        self.value = value
        self._slg = slg

    def load(self):
        def hook(arg):
            return self.value
        Plugin = type("Plugin", (), {"hook": self._slg.impl(hook)})
        return Plugin


def _load_with_api(api_mode, only_kwargs, names, values, foreign_entries, slg):
    entries = [
        _FakeEntryPoint(n, slg.project, v, slg)
        for n, v in zip(names, values)
    ]
    entries += [
        _FakeEntryPoint(fn, slg.project + "_foreign", fv, slg)
        for fn, fv in foreign_entries
    ]

    if api_mode == "modern":
        def entry_points(*args, **kwargs):
            if args or set(kwargs) != {"group"}:
                raise TypeError("modern entry_points expects only group=")
            return [ep for ep in entries if ep.group == kwargs["group"]]
    else:
        def entry_points():
            grouped = {}
            for ep in entries:
                grouped.setdefault(ep.group, []).append(ep)
            return grouped

    # load_entrypoints imports importlib.metadata lazily, so patch the module
    # attribute it reads rather than a name on the simplug module.
    original_entry_points = importlib.metadata.entry_points
    try:
        importlib.metadata.entry_points = entry_points
        slg.load_entrypoints(**only_kwargs)
    finally:
        importlib.metadata.entry_points = original_entry_points

    return slg.get_all_plugin_names(), slg.hooks.hook(0)


@settings(max_examples=50, deadline=None, database=None)
@given(data=st.data())
def test_load_entrypoints_supports_legacy_entrypoints_api(data):
    """load_entrypoints yields the same filtered, group-scoped plugins whether
    importlib.metadata.entry_points accepts group= (modern) or only returns a
    group-to-entrypoints mapping (python<3.10 fallback)."""
    names = data.draw(_plugin_name_list(max_size=3))
    values = data.draw(
        st.lists(st.integers(0, 1000), min_size=len(names), max_size=len(names))
    )
    foreign_entries = data.draw(
        st.lists(
            st.tuples(
                st.sampled_from(["fx", "fy", "fz"]),
                st.integers(0, 1000),
            ),
            max_size=2,
        )
    )

    kind = data.draw(
        st.sampled_from(
            ["default", "str_existing", "str_absent", "list_subset", "list_empty"]
        )
    )
    if kind == "default":
        only_kwargs = {}
    elif kind == "str_existing":
        only_kwargs = {
            "only": data.draw(st.sampled_from(names)) if names else _SNOWMAN
        }
    elif kind == "str_absent":
        only_kwargs = {
            "only": _SNOWMAN + data.draw(st.text(alphabet=st.sampled_from(_SAFE_CHARS), max_size=3))
        }
    elif kind == "list_subset":
        subset = (
            data.draw(st.lists(st.sampled_from(names), max_size=len(names)))
            if names
            else []
        )
        only_kwargs = {"only": subset}
    else:
        only_kwargs = {"only": []}

    only = only_kwargs.get("only", ())
    if isinstance(only, str):
        only = [only]
    expected_names = [n for n in names if not only or n in only]
    values_by_name = dict(zip(names, values))
    expected_values = [values_by_name[n] for n in expected_names]

    for api_mode in ("modern", "legacy"):
        slg = _new_simplug(f"entrypoints_{api_mode}")

        def hook(arg):
            return None

        slg.spec(hook)
        loaded_names, loaded_values = _load_with_api(
            api_mode, only_kwargs, names, values, foreign_entries, slg
        )
        assert loaded_names == expected_names
        assert loaded_values == expected_values


@settings(max_examples=50, deadline=None, database=None)
@given(data=st.data())
def test_context_only_is_always_boolean(data):
    """SimplugContext.only is always a bool: True for all-plain plugin names,
    False for all-prefixed/raw selectors, and mixed selectors raise
    SimplugException."""
    count = data.draw(st.integers(0, 4))
    tokens = []
    for _ in range(count):
        kind = data.draw(st.sampled_from(["plain", "plus", "minus", "raw"]))
        name = data.draw(_CONTEXT_TEXT)
        tokens.append((kind, name))

    selectors = []
    plain_flags = []
    for kind, name in tokens:
        if kind == "plain":
            selectors.append(name)
            plain_flags.append(True)
        elif kind == "plus":
            selectors.append("+" + name)
            plain_flags.append(False)
        elif kind == "minus":
            selectors.append("-" + name)
            plain_flags.append(False)
        else:
            selectors.append(object())
            plain_flags.append(False)

    slg = _new_simplug("context")
    if all(plain_flags):
        ctx = splug.SimplugContext(slg, selectors)
        assert ctx.only is True
    elif any(plain_flags):
        with pytest.raises(splug.SimplugException):
            splug.SimplugContext(slg, selectors)
    else:
        ctx = splug.SimplugContext(slg, selectors)
        assert ctx.only is False

    # Deterministic edge coverage for the prefixed/raw and mixed classes.
    slg_fixed = _new_simplug("context_fixed")
    assert splug.SimplugContext(slg_fixed, ["+p0"]).only is False
    assert splug.SimplugContext(slg_fixed, ["-p0", "-p1"]).only is False
    assert splug.SimplugContext(slg_fixed, [object()]).only is False
    with pytest.raises(splug.SimplugException):
        splug.SimplugContext(slg_fixed, ["p0", "+p1"])
