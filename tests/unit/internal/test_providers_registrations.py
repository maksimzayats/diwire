from __future__ import annotations

import inspect
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, cast

import pytest

from diwire import BaseScope, Lifetime, Scope
from diwire._internal.providers import ProviderDependency, ProviderSpec, ProvidersRegistrations


def _provider_spec(*, provides: type[object], scope_level: BaseScope) -> ProviderSpec:
    return ProviderSpec(
        provides=provides,
        instance=provides(),
        lifetime=Lifetime.TRANSIENT,
        scope=scope_level,
        is_async=False,
        is_any_dependency_async=False,
        needs_cleanup=False,
    )


def test_get_by_scope_returns_only_matching_provider_specs() -> None:
    registrations = ProvidersRegistrations()
    app_spec = _provider_spec(provides=type("AppService", (), {}), scope_level=Scope.APP)
    request_spec = _provider_spec(
        provides=type("RequestService", (), {}),
        scope_level=Scope.REQUEST,
    )
    registrations.add(app_spec)
    registrations.add(request_spec)

    app_scope_specs = registrations.get_by_scope(Scope.APP)
    request_scope_specs = registrations.get_by_scope(Scope.REQUEST)

    assert app_scope_specs == [app_spec]
    assert request_scope_specs == [request_spec]


def test_len_returns_total_registered_provider_specs() -> None:
    registrations = ProvidersRegistrations()
    registrations.add(_provider_spec(provides=type("FirstService", (), {}), scope_level=Scope.APP))
    registrations.add(
        _provider_spec(
            provides=type("SecondService", (), {}),
            scope_level=Scope.REQUEST,
        ),
    )

    assert len(registrations) == 2


def test_add_override_removes_previous_slot_registration() -> None:
    registrations = ProvidersRegistrations()
    service_type = type("Service", (), {})
    first_spec = _provider_spec(provides=service_type, scope_level=Scope.APP)
    second_spec = _provider_spec(provides=service_type, scope_level=Scope.APP)

    registrations.add(first_spec)
    registrations.add(second_spec)

    assert len(registrations) == 1
    assert registrations.get_by_type(service_type) is second_spec
    assert registrations.get_by_slot(second_spec.slot) is second_spec
    with pytest.raises(KeyError):
        registrations.get_by_slot(first_spec.slot)


def test_provider_spec_slot_assignment_is_unique_under_concurrency() -> None:
    initial_slot = ProviderSpec.SLOT_COUNTER
    spec_count = 128

    def _build_spec(index: int) -> ProviderSpec:
        return _provider_spec(
            provides=type(f"ConcurrentService{index}", (), {}),
            scope_level=Scope.APP,
        )

    with ThreadPoolExecutor(max_workers=32) as executor:
        slots = [spec.slot for spec in executor.map(_build_spec, range(spec_count))]

    assert len(set(slots)) == spec_count
    assert min(slots) > initial_slot


def _dependency(provides: type[object]) -> ProviderDependency:
    return ProviderDependency(
        provides=provides,
        parameter=inspect.Parameter(
            "value",
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            annotation=provides,
        ),
    )


def _consumer_spec(*, provides: type[object], dependencies: list[type[object]]) -> ProviderSpec:
    return ProviderSpec(
        provides=provides,
        concrete_type=provides,
        lifetime=Lifetime.TRANSIENT,
        scope=Scope.APP,
        is_async=False,
        is_any_dependency_async=False,
        needs_cleanup=False,
        dependencies=[_dependency(dependency) for dependency in dependencies],
    )


def _cleanup_spec(*, provides: type[object]) -> ProviderSpec:
    def provide() -> Generator[object, None, None]:
        yield provides()

    return ProviderSpec(
        provides=provides,
        generator=provide,
        lifetime=Lifetime.SCOPED,
        scope=Scope.APP,
        is_async=False,
        is_any_dependency_async=False,
        needs_cleanup=True,
    )


def _raise_stop_iteration() -> None:
    msg = "sentinel"
    raise StopIteration(msg)


def test_cleanup_flags_propagate_through_reverse_registered_chain() -> None:
    registrations = ProvidersRegistrations()
    resource_type = type("Resource", (), {})
    chain: list[tuple[type[object], type[object]]] = []
    dependency_type = resource_type
    for index in range(8):
        consumer_type = type(f"Consumer{index}", (), {})
        chain.append((consumer_type, dependency_type))
        dependency_type = consumer_type
    for consumer_type, consumer_dependency in reversed(chain):
        registrations.add(
            _consumer_spec(provides=consumer_type, dependencies=[consumer_dependency]),
        )
    assert not any(spec.needs_cleanup for spec in registrations.values())

    registrations.add(_cleanup_spec(provides=resource_type))

    assert all(spec.needs_cleanup for spec in registrations.values())


def test_cleanup_flags_reset_when_cleanup_dependency_is_replaced() -> None:
    registrations = ProvidersRegistrations()
    resource_type = type("Resource", (), {})
    middle_type = type("Middle", (), {})
    service_type = type("Service", (), {})
    registrations.add(_consumer_spec(provides=service_type, dependencies=[middle_type]))
    registrations.add(_consumer_spec(provides=middle_type, dependencies=[resource_type]))
    registrations.add(_cleanup_spec(provides=resource_type))
    assert registrations.get_by_type(service_type).needs_cleanup

    registrations.add(_provider_spec(provides=resource_type, scope_level=Scope.APP))

    assert not any(spec.needs_cleanup for spec in registrations.values())


def test_cleanup_flags_follow_restored_snapshots() -> None:
    registrations = ProvidersRegistrations()
    resource_type = type("Resource", (), {})
    service_type = type("Service", (), {})
    registrations.add(_consumer_spec(provides=service_type, dependencies=[resource_type]))
    before_resource = registrations.snapshot()
    registrations.add(_cleanup_spec(provides=resource_type))
    with_resource = registrations.snapshot()
    assert registrations.get_by_type(service_type).needs_cleanup

    registrations.restore(before_resource)
    assert not registrations.get_by_type(service_type).needs_cleanup

    registrations.restore(with_resource)
    assert registrations.get_by_type(service_type).needs_cleanup


def test_cleanup_flags_skip_missing_dependencies() -> None:
    registrations = ProvidersRegistrations()
    missing_type = type("Missing", (), {})
    resource_type = type("Resource", (), {})
    service_type = type("Service", (), {})
    registrations.add(
        _consumer_spec(provides=service_type, dependencies=[missing_type, resource_type]),
    )
    assert not registrations.get_by_type(service_type).needs_cleanup

    registrations.add(_cleanup_spec(provides=resource_type))

    assert registrations.get_by_type(service_type).needs_cleanup


def test_cleanup_flags_stop_at_first_dependency_needing_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registrations = ProvidersRegistrations()
    first_type = type("First", (), {})
    second_type = type("Second", (), {})
    third_type = type("Third", (), {})
    spec = _consumer_spec(
        provides=type("Service", (), {}),
        dependencies=[first_type, second_type, third_type],
    )
    found = {
        first_type: SimpleNamespace(needs_cleanup=False),
        second_type: SimpleNamespace(needs_cleanup=True),
        third_type: SimpleNamespace(needs_cleanup=True),
    }
    lookups: list[object] = []

    def find_by_type(dependency_type: type[object]) -> object:
        lookups.append(dependency_type)
        return found[dependency_type]

    monkeypatch.setattr(registrations, "find_by_type", find_by_type)

    registrations.add(spec)

    assert spec.needs_cleanup
    assert lookups == [first_type, second_type] * 2


@pytest.mark.parametrize("source", ["provides_attr", "lookup", "spec_bool", "cleanup_attr"])
def test_cleanup_flags_convert_stop_iteration_like_generator(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    registrations = ProvidersRegistrations()
    spec = _consumer_spec(provides=type("Service", (), {}), dependencies=[int])

    class _Dependency:
        @property
        def provides(self) -> type[object]:
            if source == "provides_attr":
                _raise_stop_iteration()
            return int

    class _FoundSpec:
        def __bool__(self) -> bool:
            if source == "spec_bool":
                _raise_stop_iteration()
            return True

        @property
        def needs_cleanup(self) -> bool:
            if source == "cleanup_attr":
                _raise_stop_iteration()
            return False

    def find_by_type(_dependency_type: object) -> _FoundSpec:
        if source == "lookup":
            _raise_stop_iteration()
        return _FoundSpec()

    spec.dependencies = [cast("Any", _Dependency())]
    monkeypatch.setattr(registrations, "find_by_type", find_by_type)

    with pytest.raises(RuntimeError, match="generator raised StopIteration") as error:
        registrations.add(spec)

    assert isinstance(error.value.__cause__, StopIteration)
    assert str(error.value.__cause__) == "sentinel"


def test_cleanup_flags_keep_stop_iteration_from_cleanup_truth_test(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registrations = ProvidersRegistrations()
    spec = _consumer_spec(provides=type("Service", (), {}), dependencies=[int])

    class _CleanupValue:
        def __bool__(self) -> bool:
            _raise_stop_iteration()
            return True

    monkeypatch.setattr(
        registrations,
        "find_by_type",
        lambda _dependency_type: SimpleNamespace(needs_cleanup=_CleanupValue()),
    )

    with pytest.raises(StopIteration, match="sentinel"):
        registrations.add(spec)
