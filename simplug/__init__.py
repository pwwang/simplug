"""A simple entrypoint-free plugin system for python"""

from __future__ import annotations

import sys
import warnings
from collections import namedtuple
from contextlib import nullcontext
from enum import Enum
from importlib import import_module
from typing import Any, Callable, Dict, Iterable, List, Tuple, Union, Optional

from diot import OrderedDiot

__version__ = "0.5.8"

__all__ = [
    "SimplugImpl",
    "SimplugException",
    "NoSuchPlugin",
    "ResultError",
    "ResultUnavailableError",
    "PluginRegistered",
    "NoPluginNameDefined",
    "HookSignatureDifferentFromSpec",
    "NoSuchHookSpec",
    "HookRequired",
    "HookSpecExists",
    "AsyncImplOnSyncSpecError",
    "SyncImplOnAsyncSpecWarning",
    "MultipleImplsForSingleResultHookWarning",
    "ImplMightNeedInstanceWarning",
    "SimplugResult",
    "SimplugWrapper",
    "SimplugHook",
    "SimplugHookAsync",
    "SimplugHooks",
    "SimplugContext",
    "Simplug",
]


class SimplugImpl:
    """A namedtuple wrapper for hook implementation.

    This is used to mark the method/function to be an implementation of a hook.

    Args:
        impl: The hook implementation
        has_self: Whether the first argument is `self`
    """

    __slots__ = ("impl", "has_self")

    def __init__(self, impl: Callable, has_self: bool):
        self.impl = impl
        self.has_self = has_self

    def __call__(self, *args: Any, **kwds: Any) -> Any:
        return self.impl(*args, **kwds)

    def __get__(self, obj: Any, objtype: type | None = None) -> "SimplugImpl":
        """Descriptor protocol to make this work as a bound method when accessed
        on an instance."""
        if obj is None:
            # When accessed on the class, return the SimplugImpl itself
            return self
        if self.has_self:
            # Return a bound method-like callable that auto-passes the instance
            # but still appears as a SimplugImpl
            class BoundSimplugImpl(SimplugImpl):
                def __init__(self, original_impl: "SimplugImpl", instance: Any) -> None:
                    super().__init__(original_impl.impl, original_impl.has_self)
                    self.instance = instance

                def __call__(self, *args: Any, **kwargs: Any) -> Any:
                    return self.impl(self.instance, *args, **kwargs)

                def __get__(
                    self, obj: Any, objtype: type | None = None
                ) -> "SimplugImpl":  # pragma: no cover
                    # Handle super() calls - when accessed on another instance
                    if obj is None:
                        return self
                    # For super() calls, we want to call with the new instance
                    # Create a new bound method for the new instance
                    return BoundSimplugImpl(SimplugImpl(self.impl, self.has_self), obj)

            return BoundSimplugImpl(self, obj)
        else:
            # For non-self methods, still return the original SimplugImpl
            return self


SimplugImplCall = namedtuple(
    "SimplugImplCall",
    ["plugin", "impl", "args", "kwargs"],
)
SimplugImplCall.__doc__ = """A namedtuple wrapper for hook implementation call.

Args:
    plugin: The name of the plugin
    impl: The hook implementation
    args: The positional arguments
    kwargs: The keyword arguments
"""


class SimplugException(Exception):
    """Base exception class for simplug"""


class NoSuchPlugin(SimplugException):
    """When a plugin cannot be imported"""


class ResultError(SimplugException):
    """When a result is not available or an error occurs while getting it"""


class ResultUnavailableError(SimplugException):
    """When a result is not available"""


class PluginRegistered(SimplugException):
    """When a plugin with a name already registered"""


class NoPluginNameDefined(SimplugException):
    """When the name of the plugin cannot be found"""


class HookSignatureDifferentFromSpec(SimplugException):
    """When the hook signature is different from spec"""


class NoSuchHookSpec(SimplugException):
    """When implemented a undefined hook or calling a non-exist hook"""


class HookRequired(SimplugException):
    """When a required hook is not implemented"""


class HookSpecExists(SimplugException):
    """When a hook has already been defined"""


class AsyncImplOnSyncSpecError(SimplugException):
    """When an async implementation on a sync hook"""


class SyncImplOnAsyncSpecWarning(Warning):
    """When a sync implementation on an async hook"""


class MultipleImplsForSingleResultHookWarning(Warning):
    """When multiple implementations for a single-result hook"""


class ImplMightNeedInstanceWarning(Warning):
    """When an implementation might need an instance (self) but not defined as such"""


class SimplugResult(Enum):
    """Way to get the results from the hooks

    Available result types:
    - ALL: Execute all implementations for the hook
    - ALL_AVAILS: Get non-`None` results
    - FIRST: Get the first result, ordered by priority
        Don't execute the other implementations
    - LAST: Get the last result, ordered by priority
        Don't execute the other implementations
    - ALL_FIRST: Get the first result from each implementation and
        execute the other implementations
    - ALL_LAST: Get the last result from each implementation and
        execute the other implementations
    - TRY_*: Return `None` instead of raising `ResultUnavailableError` when
        no result is available
    - SINGLE: Get the result from a single implementation
    """

    # 0b  1    1    1    1111
    #    TRY  ALL AVAIL   ID
    ALL = 0b010_0000  # 64
    ALL_AVAILS = 0b011_0001  # 97
    ALL_FIRST = 0b010_0010  # 66
    TRY_ALL_FIRST = 0b110_0010  # 194
    ALL_LAST = 0b010_0011  # 67
    TRY_ALL_LAST = 0b110_0011  # 195
    ALL_FIRST_AVAIL = 0b011_0100  # 102
    TRY_ALL_FIRST_AVAIL = 0b111_0100  # 230
    ALL_LAST_AVAIL = 0b011_0101  # 103
    TRY_ALL_LAST_AVAIL = 0b111_0101  # 231
    FIRST = 0b000_0110  # 10
    TRY_FIRST = 0b100_0110  # 138
    LAST = 0b000_0111  # 11
    TRY_LAST = 0b100_0111  # 139
    FIRST_AVAIL = 0b001_1000  # 46
    TRY_FIRST_AVAIL = 0b101_1000  # 174
    LAST_AVAIL = 0b001_1001  # 47
    TRY_LAST_AVAIL = 0b101_1001  # 175
    SINGLE = 0b000_1010  # 18
    TRY_SINGLE = 0b100_1010  # 146


def makecall(call: SimplugImplCall, async_hook: bool = False) -> Any:
    """Make a call to an implementation and arguments

    Args:
        call: 3-element tuple of (implementation, args, kwargs)
        async_hook: Whether this is being called from an async hook

    Returns:
        The result of the call
    """
    import inspect

    spec_prefix = "[async]" if async_hook else ""
    err_msg = (
        "Error while calling hook implementation, "
        f"plugin={call.plugin}; spec={spec_prefix}{call.impl.__name__}"
    )
    if inspect.iscoroutinefunction(call.impl):

        async def coro():
            try:
                return await call.impl(*call.args, **call.kwargs)
            except Exception as exc:
                raise ResultError(err_msg) from exc

        return coro()

    try:
        out = call.impl(*call.args, **call.kwargs)
    except Exception as exc:
        raise ResultError(err_msg) from exc

    if async_hook:

        async def coro():
            return out

        return coro()

    return out


class SimplugWrapper:
    """A wrapper for plugin

    Args:
        plugin: A object or a string indicating the plugin as a module
        batch_index: The batch_index when the plugin is registered
            >>> simplug = Simplug()
            >>> simplug.register('plugin1', 'plugin2') # batch 0
            >>>                 # index:0,  index:1
            >>> simplug.register('plugin3', 'plugin4') # batch 1
            >>>                 # index:0,  index:1
        index: The index when the plugin is registered

    Attributes:
        plugin: The raw plugin object
        priority: A 2-element tuple used to prioritize the plugins
            - If `plugin.priority` is specified, use it as the first element
                and batch_index will be the second element
            - Otherwise, batch_index the first and index the second.
            - Smaller number has higher priority
            - Negative numbers allowed

    Raises:
        NoSuchPlugin: When a string is passed in and the plugin cannot be
            imported as a module
    """

    plugin: Any
    _name: Optional[str]
    priority: Tuple[int, int]
    enabled: bool
    _instance_check: Optional[Tuple[Any, bool]]

    def __init__(self, plugin: Any, batch_index: int, index: int) -> None:
        import inspect

        self.plugin = self._name = None
        if isinstance(plugin, str):
            try:
                self.plugin = import_module(plugin)
            except ImportError as exc:
                raise NoSuchPlugin(plugin).with_traceback(exc.__traceback__) from None

        elif isinstance(plugin, tuple):
            # plugin load from entrypoint
            # name specified as second element explicitly
            self.plugin, self._name = plugin

        else:
            self.plugin = plugin

        priority = getattr(self.plugin, "priority", None)
        self.priority: Tuple[int, int] = (
            (batch_index, index) if priority is None else (priority, batch_index)
        )

        instantiate = getattr(self.plugin, "instantiate", False)
        if instantiate and inspect.isclass(self.plugin):
            self.plugin = self.plugin()

        self.enabled = True  # type: bool
        # (cls.__init__, can_instantiate): computed from the class signature once,
        # so a hook call does not rebuild it through inspect on every invocation.
        self._instance_check = None

    @property
    def version(self) -> Optional[str]:
        """Try to get the version of the plugin.

        If the attribute `version` is definied, use it. Otherwise, try to check
        if `__version__` is defined. If neither is defined, return None.

        Returns:
            In the priority order of plugin.version, plugin.__version__
            and None
        """
        return getattr(
            self.plugin, "version", getattr(self.plugin, "__version__", None)
        )

    __version__ = version

    @property
    def name(self) -> str:
        """Try to get the name of the plugin.

        A lowercase name is recommended.

        if `<plugin>.name` is defined, then the name is used. Otherwise,
        `<plugin>.__name__` is used. Finally, `<plugin>.__class__.__name__` is
        tried.

        Raises:
            NoPluginNameDefined: When a name cannot be retrieved.

        Returns:
            The name of the plugin
        """
        if self._name is not None:
            return self._name

        try:
            return self.plugin.name
        except AttributeError:
            pass

        try:
            return self.plugin.__name__.lower()
        except AttributeError:
            pass

        try:
            return self.plugin.__class__.__name__.lower()
        except AttributeError:  # pragma: no cover
            pass

        raise NoPluginNameDefined(str(self.plugin))  # pragma: no cover

    @property
    def is_class(self) -> bool:
        """Whether the plugin is a class

        Returns:
            True if the plugin is a class, False otherwise
        """
        import inspect

        return inspect.isclass(self.plugin)

    def enable(self) -> None:
        """Enable this plugin"""
        self.enabled = True

    def disable(self) -> None:
        """Disable this plugin"""
        self.enabled = False

    def hook(self, name: str) -> Optional[SimplugImpl]:
        """Get the hook implementation of this plugin by name

        Args:
            name: The name of the hook

        Returns:
            The wrapper of the implementation. If the implementation is not
                found or it's not decorated by `simplug.impl`, None will be
                returned.
        """
        ret = getattr(self.plugin, name, None)
        if not isinstance(ret, SimplugImpl):
            return None

        return ret

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, self.__class__):
            return False
        return self.plugin is other.plugin

    def __ne__(self, other: Any) -> bool:
        return not self.__eq__(other)


class SimplugHook:
    """A hook of a plugin

    Args:
        simplug_hooks: The SimplugHooks object
        spec: The specification of the hook
        required: Whether this hook is required to be implemented
        result: Way to collect the results from the hook

    Attributes:
        name: The name of the hook
        simplug_hooks: The SimplugHooks object
        spec: The specification of the hook
        required: Whether this hook is required to be implemented
        result: Way to collect the results from the hook
        debug: Whether to print debug messages
        warn_sync_impl_on_async: Whether to warn about sync implementations
            on async hooks
    """

    simplug_hooks: "SimplugHooks"
    spec: Callable[..., Any]
    name: str
    required: bool
    result: Union[SimplugResult, Callable]
    debug: bool
    warn_sync_impl_on_async: bool

    def __init__(
        self,
        simplug_hooks: "SimplugHooks",
        spec: Callable[..., Any],
        required: bool,
        result: Union[SimplugResult, Callable],
        warn_sync_impl_on_async: bool = False,
    ) -> None:
        self.simplug_hooks = simplug_hooks
        self.spec = spec
        self.name = spec.__name__
        self.required = required
        self.result = result
        self.debug = False
        self.warn_sync_impl_on_async = warn_sync_impl_on_async

    def _prepare_plugin_args(
        self, plugin: SimplugWrapper, hook: SimplugImpl, args: Tuple[Any, ...]
    ) -> Tuple[Any, ...]:
        """Prepare arguments for calling a plugin hook implementation.

        Args:
            plugin: The plugin wrapper
            hook: The hook implementation (SimplugImpl)
            args: The original arguments to the hook

        Returns:
            Tuple of prepared arguments for the hook implementation
        """
        import inspect

        if not hook.has_self:
            return args

        self_obj = plugin.plugin
        if inspect.isclass(self_obj):
            # Try to instantiate the class if it has no required parameters.
            # The answer depends only on the class signature, which inspect would
            # otherwise re-parse and compile on every hook call; it is cached per
            # plugin and recomputed when the class replaces its __init__.
            init = getattr(self_obj, "__init__", None)
            check = plugin._instance_check
            if check is None or check[0] is not init:
                try:
                    sig = inspect.signature(self_obj)
                    required_params = [
                        p
                        for p in sig.parameters.values()
                        if (
                            p.kind
                            in (
                                inspect.Parameter.POSITIONAL_ONLY,
                                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                            )
                            and p.default is inspect.Parameter.empty
                            and p.name != "self"
                        )
                    ]
                    check = (init, not required_params)
                except (TypeError, ValueError):  # pragma: no cover
                    # More specific exception handling
                    # Fallback to passing the class if instantiation fails
                    check = (init, False)
                plugin._instance_check = check
            if check[1]:
                try:
                    self_obj = self_obj()
                except (TypeError, ValueError):  # pragma: no cover
                    # Fallback to passing the class if instantiation fails
                    pass

        return (self_obj, *args)

    def _get_results(
        self,
        calls: List[SimplugImplCall],
        plugin: Optional[str],
        result: Optional[Union[SimplugResult, Callable, int]] = None,
    ) -> Any:
        """Get the results according to self.result"""
        result = self.result if result is None else result

        if callable(result):
            if self.debug:
                print(
                    "[simplug] - Gathering results using "
                    f"custom function {result.__name__}"
                )
            return result(calls)

        if isinstance(result, SimplugResult):
            result = result.value

        # 0b  1    1    1    1111
        #    TRY  ALL AVAIL   ID
        if result & 0b100_0000:
            try:
                return self._get_results(calls, plugin, result & 0b011_1111)
            except ResultUnavailableError:
                return None

        if result & 0b010_0000:
            out = [makecall(call) for call in calls]
            if result == SimplugResult.ALL.value:
                if self.debug:
                    print("[simplug] - Returning all results")
                return out
            if result == SimplugResult.ALL_AVAILS.value:
                if self.debug:
                    print("[simplug] - Returning all available (non-None) results")
                return [x for x in out if x is not None]
            if result == SimplugResult.ALL_FIRST.value:
                if not out:
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning first result")
                return out[0]
            if result == SimplugResult.ALL_LAST.value:
                if not out:
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning last result")
                return out[-1]
            if result == SimplugResult.ALL_FIRST_AVAIL.value:
                if not out or all(x is None for x in out):
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning first available (non-None) result")
                return next(x for x in out if x is not None)
            if result == SimplugResult.ALL_LAST_AVAIL.value:
                if not out or all(x is None for x in out):
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning last available (non-None) result")
                return next(x for x in reversed(out) if x is not None)

        if result == SimplugResult.FIRST.value:
            if not calls:
                raise ResultUnavailableError
            if self.debug:
                print("[simplug] - Returning first result")
            return makecall(calls[0])
        if result == SimplugResult.LAST.value:
            if not calls:
                raise ResultUnavailableError
            if self.debug:
                print("[simplug] - Returning last result")
            return makecall(calls[-1])
        if result == SimplugResult.FIRST_AVAIL.value:
            for call in calls:
                ret = makecall(call)
                if ret is not None:
                    if self.debug:
                        print("[simplug] - Returning first available (non-None) result")
                    return ret
            raise ResultUnavailableError
        if result == SimplugResult.LAST_AVAIL.value:
            for call in reversed(calls):
                ret = makecall(call)
                if ret is not None:
                    if self.debug:
                        print("[simplug] - Returning last available (non-None) result")
                    return ret
            raise ResultUnavailableError
        if result == SimplugResult.SINGLE.value:
            if not calls:
                raise ResultUnavailableError
            for call in calls:
                if call.plugin == plugin:
                    if self.debug:
                        print(
                            f"[simplug] - Returning single result from plugin {plugin}"
                        )
                    return makecall(call)
            if plugin is not None:
                raise ResultUnavailableError
            if len(calls) > 1:
                warnings.warn(
                    f"More than one implementation of {self.name} found, "
                    "but a single result is expected. Using the last one.",
                    MultipleImplsForSingleResultHookWarning,
                )
            if self.debug:
                print(
                    f"[simplug] - Returning single result from the last plugin "
                    f"{calls[-1].plugin}"
                )
            return makecall(calls[-1])

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Call the hook in your system

        Args:
            *args: args for the hook
            **kwargs: kwargs for the hook

        Returns:
            Depending on `self.result`:
            - SimplugResult.ALL: Get all the results from the hook, as a list
                including `NONE`s
            - SimplugResult.ALL_AVAILS: Get all the results from the hook,
                as a list, not including `NONE`s
            - SimplugResult.FIRST: Get the none-`None` result from the
                first plugin only (ordered by priority)
            - SimplugResult.LAST: Get the none-`None` result from
                the last plugin only
        """
        self.simplug_hooks._sort_registry()
        if (
            self.result not in (SimplugResult.SINGLE, SimplugResult.TRY_SINGLE)
            and "__plugin" in kwargs
        ):
            raise ValueError(
                "Cannot use __plugin with non-SimplugResult.(TRY_)SINGLE hooks"
            )

        if self.debug:
            print(
                f"[simplug] Calling hook {self.name} with args={args}, kwargs={kwargs}, "
                f"result={self.result}"
            )

        _plugin = kwargs.pop("__plugin", None)
        calls = []
        for plugin in self.simplug_hooks._registry.values():
            if not plugin.enabled:
                continue
            hook = plugin.hook(self.name)

            if hook is not None:
                plugin_args = self._prepare_plugin_args(plugin, hook, args)
                if self.debug:
                    print(f"[simplug] - Pushing call {plugin.name}.{self.name}")

                calls.append(
                    SimplugImplCall(plugin.name, hook.impl, plugin_args, kwargs)
                )

        return self._get_results(calls, plugin=_plugin)


class SimplugHookAsync(SimplugHook):
    """Wrapper of an async hook"""

    async def _get_results(
        self,
        calls: List[SimplugImplCall],
        plugin: Optional[str],
        result: Optional[Union[SimplugResult, Callable, int]] = None,
    ) -> Any:
        """Get the results according to self.result"""
        result = self.result if result is None else result

        if callable(result):
            if self.debug:
                print(
                    "[simplug] - Gathering results using "
                    f"custom async function {result.__name__}"
                )
            return await result(calls)

        if isinstance(result, SimplugResult):
            result = result.value

        # 0b  1    1    1    1111
        #    TRY  ALL AVAIL   ID
        if result & 0b100_0000:
            try:
                return await self._get_results(
                    calls,
                    plugin,
                    result & 0b011_1111,
                )
            except ResultUnavailableError:
                return None

        if result & 0b010_0000:
            out = [await makecall(call, True) for call in calls]
            if result == SimplugResult.ALL.value:
                if self.debug:
                    print("[simplug] - Returning all results")
                return out
            if result == SimplugResult.ALL_AVAILS.value:
                if self.debug:
                    print("[simplug] - Returning all available (non-None) results")
                return [x for x in out if x is not None]
            if result == SimplugResult.ALL_FIRST.value:
                if not out:
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning first result")
                return out[0]
            if result == SimplugResult.ALL_LAST.value:
                if not out:
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning last result")
                return out[-1]
            if result == SimplugResult.ALL_FIRST_AVAIL.value:
                if not out or all(x is None for x in out):
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning first available (non-None) result")
                return next(x for x in out if x is not None)
            if result == SimplugResult.ALL_LAST_AVAIL.value:
                if not out or all(x is None for x in out):
                    raise ResultUnavailableError
                if self.debug:
                    print("[simplug] - Returning last available (non-None) result")
                return next(x for x in reversed(out) if x is not None)

        if result == SimplugResult.FIRST.value:
            if not calls:
                raise ResultUnavailableError
            if self.debug:
                print("[simplug] - Returning first result")
            return await makecall(calls[0], True)
        if result == SimplugResult.LAST.value:
            if not calls:
                raise ResultUnavailableError
            if self.debug:
                print("[simplug] - Returning last result")
            return await makecall(calls[-1], True)
        if result == SimplugResult.FIRST_AVAIL.value:
            for call in calls:
                ret = await makecall(call, True)
                if ret is not None:
                    if self.debug:
                        print("[simplug] - Returning first available (non-None) result")
                    return ret
            raise ResultUnavailableError
        if result == SimplugResult.LAST_AVAIL.value:
            for call in reversed(calls):
                ret = await makecall(call, True)
                if ret is not None:
                    if self.debug:
                        print("[simplug] - Returning last available (non-None) result")
                    return ret
            raise ResultUnavailableError
        if result == SimplugResult.SINGLE.value:
            if not calls:
                raise ResultUnavailableError
            for call in calls:
                if call.plugin == plugin:
                    if self.debug:
                        print(
                            f"[simplug] - Returning single result from plugin {plugin}"
                        )
                    return await makecall(call, True)
            if plugin is not None:
                raise ResultUnavailableError
            if len(calls) > 1:
                warnings.warn(
                    f"More than one implementation of {self.name} found, "
                    "but no plugin was specified. Using the last one.",
                    MultipleImplsForSingleResultHookWarning,
                )
            if self.debug:
                print(
                    f"[simplug] - Returning single result from the last plugin "
                    f"{calls[-1].plugin}"
                )
            return await makecall(calls[-1], True)

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Call the hook in your system asynchronously

        Args:
            *args: args for the hook
            **kwargs: kwargs for the hook

        Returns:
            Depending on `self.result`:
            - SimplugResult.ALL: Get all the results from the hook, as a list
                including `NONE`s
            - SimplugResult.ALL_AVAILS: Get all the results from the hook,
                as a list, not including `NONE`s
            - SimplugResult.FIRST: Get the none-`None` result from the
                first plugin only (ordered by priority)
            - SimplugResult.LAST: Get the none-`None` result from
                the last plugin only
        """
        self.simplug_hooks._sort_registry()
        if (
            self.result not in (SimplugResult.SINGLE, SimplugResult.TRY_SINGLE)
            and "__plugin" in kwargs
        ):
            raise ValueError(
                "Cannot use __plugin with non-SimplugResult.(TRY_)SINGLE hooks"
            )

        if self.debug:
            print(
                f"[simplug] Calling async hook {self.name} with args={args}, "
                f"kwargs={kwargs}, result={self.result}"
            )

        _plugin = kwargs.pop("__plugin", None)
        calls = []
        for plugin in self.simplug_hooks._registry.values():
            if not plugin.enabled:
                continue
            hook = plugin.hook(self.name)
            if hook is None:  # pragma: no cover
                continue

            plugin_args = self._prepare_plugin_args(plugin, hook, args)
            if self.debug:
                print(f"[simplug] - Pushing call {plugin.name}.{self.name}")
            calls.append(SimplugImplCall(plugin.name, hook.impl, plugin_args, kwargs))

        return await self._get_results(calls, plugin=_plugin)


class SimplugHooks:
    """The hooks manager

    Methods in this class are prefixed with a underscore to attributes clean
    for hooks.

    To call a hook in your system:
    >>> simplug.hooks.<hook_name>(<args>)

    Attributes:
        _registry: The plugin registry
        _specs: The registry for the hook specs
        _registry_sorted: Whether the plugin registry has been sorted already
    """

    _registry: OrderedDiot
    _specs: Dict[str, Union["SimplugHook", "SimplugHookAsync"]]
    _registry_sorted: bool

    def __init__(self) -> None:

        self._registry = OrderedDiot()  # type: ignore
        self._specs: Dict[str, Union[SimplugHook, SimplugHookAsync]] = {}
        self._registry_sorted = False

    def _register(self, plugin: SimplugWrapper) -> None:
        """Register a plugin (already wrapped by SimplugWrapper)

        Args:
            plugin: The plugin wrapper

        Raises:
            HookRequired: When a required hook is not implemented
            HookSignatureDifferentFromSpec: When the arguments of a hook
                implementation is different from its specification
        """
        import inspect

        if plugin.name in self._registry and plugin != self._registry[plugin.name]:
            raise PluginRegistered(
                f"Another plugin named {plugin.name} " "has already been registered."
            )
        # check if required hooks implemented
        # and signature
        has_self_warned: bool = False
        for specname, spec in self._specs.items():
            hook = plugin.hook(specname)
            if spec.required and hook is None:
                raise HookRequired(
                    f"{specname}, but not implemented " f"in plugin {plugin.name}"
                )
            if hook is None:  # pragma: no cover
                continue

            impl_params = list(inspect.signature(hook.impl).parameters.keys())
            spec_params = list(inspect.signature(spec.spec).parameters.keys())

            if len(impl_params) > 0 and impl_params[0] == "self":
                impl_params = impl_params[1:]
            if len(spec_params) > 0 and spec_params[0] == "self":
                spec_params = spec_params[1:]

            if impl_params != spec_params:
                raise HookSignatureDifferentFromSpec(
                    f"{specname!r} in plugin {plugin.name}\n"
                    f"Expect {spec_params}, "
                    f"but got {impl_params}"
                )

            if (
                isinstance(spec, SimplugHookAsync)
                and spec.warn_sync_impl_on_async
                and not inspect.iscoroutinefunction(hook.impl)
            ):
                warnings.warn(
                    f"Sync implementation on async hook "
                    f"{specname!r} in plugin {plugin.name}",
                    SyncImplOnAsyncSpecWarning,
                )

            if not isinstance(spec, SimplugHookAsync) and inspect.iscoroutinefunction(
                hook.impl
            ):
                raise AsyncImplOnSyncSpecError(
                    f"Sync hook {specname!r} should be implemented by "
                    f"a sync function, async implementation "
                    f"'{hook.impl.__name__}' "
                    f"found for plugin '{plugin.name}'"
                )

            if hook.has_self and plugin.is_class and not has_self_warned:
                warnings.warn(
                    f"The implementation '{hook.impl.__name__}' of hook "
                    f"'{specname}' in plugin '{plugin.name}' might need an "
                    "instance (self), but the plugin is a class. "
                    "Please register your plugin as an instance of the class.",
                    ImplMightNeedInstanceWarning,
                )
                has_self_warned = True

        self._registry[plugin.name] = plugin

    def _sort_registry(self) -> None:
        """Sort the registry by the priority only once"""
        if self._registry_sorted:
            return
        orderedkeys = self._registry.__diot__["orderedkeys"]
        self._registry.__diot__["orderedkeys"] = sorted(
            orderedkeys, key=lambda plug: self._registry[plug].priority
        )
        self._registry_sorted = True

    def __getattr__(self, name: str) -> Union["SimplugHook", "SimplugHookAsync"]:
        """Get the hook by name

        Args:
            name: The hook name

        Returns:
            The SimplugHook object

        Raises:
            NoSuchHookSpec: When the hook has no specification defined.
        """
        try:
            return self._specs[name]
        except KeyError as exc:
            raise NoSuchHookSpec(name).with_traceback(exc.__traceback__) from None


class SimplugContext:
    """The context manager for enabling or disabling a set of plugins"""

    only: bool
    plugins: Iterable[Any]
    simplug: "Simplug"
    orig_registry: OrderedDiot
    orig_status: Dict[str, bool]

    def __init__(self, simplug: "Simplug", plugins: Iterable[Any]) -> None:
        self.only = self._check_plugins(plugins)
        self.plugins = plugins
        self.simplug = simplug
        self.orig_registry = simplug.hooks._registry.copy()
        self.orig_status = {
            name: plugin.enabled for name, plugin in self.orig_registry.items()
        }

    def _check_plugins(self, plugins: Iterable[Any]) -> bool:
        """Check if the given plugins are valid and if all are only mode
        (without prefixes) return True"""
        onlys = [
            isinstance(plug, str) and not plug.startswith(("+", "-"))
            for plug in plugins
        ]
        if all(onlys):
            return True
        if any(onlys):
            raise SimplugException(
                "The plugins should be all with prefixes (+, -) or without."
            )
        return False

    def _raise(self, exc: Exception) -> None:
        """Raise the exception and restore the original status"""
        self.__exit__(*sys.exc_info())
        raise exc

    def __enter__(self) -> None:
        if self.only:
            for plugin in self.orig_registry.values():
                plugin.disable()

        # raw
        orig_names = list(self.orig_registry)
        orig_raws = [plugin.plugin for plugin in self.orig_registry.values()]

        for plugin in self.plugins:
            if plugin in self.orig_registry.values():
                plugin.enable()
            elif plugin in orig_raws:
                name = orig_names[orig_raws.index(plugin)]
                self.orig_registry[name].enable()
            elif not isinstance(plugin, str):
                self.simplug.register(plugin)
            elif plugin.startswith("-"):
                if plugin[1:] in self.orig_registry:
                    self.orig_registry[plugin[1:]].disable()
            else:
                plugin = plugin[1:] if plugin.startswith("+") else plugin
                if plugin not in self.orig_registry:
                    self._raise(NoSuchPlugin(plugin))
                self.orig_registry[plugin].enable()

    def __exit__(self, *exc: Any) -> None:
        self.simplug.hooks._registry = self.orig_registry
        for name, status in self.orig_status.items():
            self.simplug.hooks._registry[name].enabled = status


class Simplug:
    """The plugin manager for simplug

    Attributes:
        PROJECTS: The projects registry, to make sure the same `Simplug`
            object by the name project name.

        _batch_index: The batch index for plugin registration
        hooks: The hooks manager
        _inited: Whether `__init__` has already been called. Since the
            `__init__` method will be called after `__new__`, this is used to
            avoid `__init__` to be called more than once
    """

    PROJECTS: Dict[str, "Simplug"] = {}

    _batch_index: int
    hooks: SimplugHooks
    project: str
    _inited: bool

    def __new__(cls, project: str) -> "Simplug":
        if project not in cls.PROJECTS:
            obj = super().__new__(cls)
            obj.__init__(project)  # type: ignore
            cls.PROJECTS[project] = obj

        return cls.PROJECTS[project]

    def __init__(self, project: str) -> None:
        if getattr(self, "_inited", None):
            return
        self._batch_index = 0
        self.hooks = SimplugHooks()
        self.project = project
        self._inited = True

    def load_entrypoints(
        self,
        group: Optional[str] = None,
        only: Union[str, Iterable[str]] = (),
    ) -> None:
        """Load plugins from setuptools entry_points

        Args:
            group: The group of the entry_points
            only: The names of the entry_points to load. If it's a str, it
                means only load this entry_point. If it's a list of str, it
                means load all the entry_points in the list.
        """
        from importlib import metadata

        group = group or self.project

        if isinstance(only, str):
            only = [only]

        try:
            eps = metadata.entry_points(group=group)  # type: ignore
        except TypeError:  # pragma: no cover
            eps = metadata.entry_points().get(group, [])  # type: ignore

        for ep in eps:
            if only and ep.name not in only:
                continue

            plugin = ep.load()
            self.register((plugin, ep.name))

    def register(self, *plugins: Any) -> None | Callable:
        """Register plugins

        Args:
            *plugins: The plugins, each of which could be a str, indicating
                that the plugin is a module and will be imported by
                `__import__`; or an object with the hook implementations as
                its attributes.
        """
        for i, plugin in enumerate(plugins):
            plugin = SimplugWrapper(plugin, self._batch_index, i)
            self.hooks._register(plugin)

        self._batch_index += 1

        if len(plugins) == 1 and callable(plugins[0]):
            # allow to use as a decorator
            return plugins[0]

        return None

    def get_plugin(self, name: str, raw: bool = False) -> Union[SimplugWrapper, Any]:
        """Get the plugin wrapper or the raw plugin object

        Args:
            name: The name of the plugin
            raw: Get the raw plugin object (the one when it's registered)
                If a plugin is a module and registered by its name, the
                module is returned

        Raises:
            NoSuchPlugin: When the plugin does not exist

        Returns:
            The plugin wrapper or raw plugin
        """
        if name not in self.hooks._registry:
            raise NoSuchPlugin(name)
        wrapper = self.hooks._registry[name]
        return wrapper.plugin if raw else wrapper

    def get_all_plugins(self, raw: bool = False) -> Dict[str, Any]:
        """Get a mapping of all plugins

        Args:
            raw: Whether return the raw plugin or not
                (the one when it's registered)
                If a plugin is registered as a module by its name, the module
                is returned.

        Returns:
            The mapping of all plugins
        """
        if not raw:
            return self.hooks._registry
        return OrderedDiot(
            [(name, plugin.plugin) for name, plugin in self.hooks._registry.items()]
        )

    def get_enabled_plugins(self, raw: bool = False) -> Dict[str, Any]:
        """Get a mapping of all enabled plugins

        Args:
            raw: Whether return the raw plugin or not
                (the one when it's registered)
                If a plugin is registered as a module by its name, the module
                is returned.

        Returns:
            The mapping of all enabled plugins
        """
        return OrderedDiot(
            [
                (name, plugin.plugin if raw else plugin)
                for name, plugin in self.hooks._registry.items()
                if plugin.enabled
            ]
        )

    def get_all_plugin_names(self) -> List[str]:
        """Get the names of all plugins

        Returns:
            The names of all plugins
        """
        return list(self.hooks._registry.keys())

    def get_enabled_plugin_names(self) -> List[str]:
        """Get the names of all enabled plugins

        Returns:
            The names of all enabled plugins
        """
        return [name for name, plugin in self.hooks._registry.items() if plugin.enabled]

    def plugins_context(
        self, plugins: Optional[Iterable[Any]]
    ) -> Union[SimplugContext, nullcontext]:
        """A context manager with given plugins enabled or disabled

        Args:
            plugins: The plugin names or plugin objects
                If the given plugin does not exist, register it.
                None to not enable or disable anything.
                When the context exits, the original status of the plugins
                will be restored.
                You can use `+` or `-` to enable or disable a plugin. If a
                plugin is already enabled or disabled, it will be ignored.
                If a plugin name is given without a prefix, it will be
                enabled and all other plugins will be disabled. If a plugin
                is given as a plugin itself, not a name, it will be regarded as
                `+`.

        Examples:
            >>> # enabled: plugin1, plugin2; disabled: plugin3
            >>> with simplug.plugins_context(['plugin3']):
            >>>     # enabled: plugin3; disabled: plugin1, plugin2
            >>>     pass
            >>> # enabled: plugin1, plugin2; disabled: plugin3
            >>> with simplug.plugins_context(['+plugin3']):
            >>>     # enabled: plugin1, plugin2, plugin3
            >>>     pass
            >>> # enabled: plugin1, plugin2; disabled: plugin3
            >>> with simplug.plugins_context(['-plugin1']):
            >>>     # enabled: plugin2; disabled: plugin1, plugin3
            >>>     pass
            >>> # enabled: plugin1, plugin2; disabled: plugin3
            >>> with simplug.plugins_context(['-plugin1', '+plugin3']):
            >>>     # enabled: plugin2, plugin3; disabled: plugin1
            >>>     pass

        Returns:
            The context manager
        """
        if plugins is None:
            return nullcontext()
        return SimplugContext(self, plugins)

    def enable(self, *names: str) -> None:
        """Enable plugins by names

        Args:
            *names: The names of the plugin
        """
        for name in names:
            self.get_plugin(name).enable()

    def disable(self, *names: str) -> None:
        """Disable plugins by names

        Args:
            names: The names of the plugin
        """
        for name in names:
            self.get_plugin(name).disable()

    def spec(
        self,
        hook: Optional[Callable[..., Any]] = None,
        required: bool = False,
        result: Union[SimplugResult, Callable] = SimplugResult.ALL_AVAILS,
        warn_sync_impl_on_async: bool = True,
    ) -> Callable[..., Any]:
        """A decorator to define the specification of a hook

        Args:
            hook: The hook spec. If it is None, that means this decorator is
                called with arguments, and it should be keyword arguments.
                Otherwise, it is called like this `simplug.spec`
            required: Whether this hook is required to be implemented.
            result: How should we collect the results from the plugins
            warn_sync_impl_on_async: Whether to warn when a sync implementation

        Raises:
            HookSpecExists: If a hook spec with the same name (`hook.__name__`)
                 is already defined.

        Returns:
            A decorator function of other argument is passed, or the hook spec
                itself.
        """
        import inspect

        if hook is None:
            return lambda hk: self.spec(
                hk,
                required=required,
                result=result,
                warn_sync_impl_on_async=warn_sync_impl_on_async,
            )

        hook_name = hook.__name__
        if hook_name in self.hooks._specs:
            raise HookSpecExists(hook_name)

        if inspect.iscoroutinefunction(hook):
            self.hooks._specs[hook_name] = SimplugHookAsync(
                self.hooks,
                hook,
                required,
                result,
                warn_sync_impl_on_async,
            )
        else:
            self.hooks._specs[hook_name] = SimplugHook(
                self.hooks,
                hook,
                required,
                result,
            )

        return hook

    def impl(self, hook: Callable[..., Any]) -> SimplugImpl:
        """A decorator for the implementation of a hook

        Args:
            hook: The hook implementation

        Raises:
            NoSuchHookSpec: When no specification is defined for this hook

        Returns:
            The wrapped hook implementation by `SimplugImpl`
        """
        import inspect

        if hook.__name__ not in self.hooks._specs:
            raise NoSuchHookSpec(hook.__name__)
        return SimplugImpl(hook, "self" in inspect.signature(hook).parameters)
