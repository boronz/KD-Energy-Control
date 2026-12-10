from __future__ import annotations

from hems.core.device_registry import CAPABILITY_ACTIONS
from hems.core.domain import CommandAction
from hems.plugins.registry import plugin_manifests


def test_every_declared_plugin_command_maps_to_a_capability() -> None:
    problems: list[str] = []
    for manifest in plugin_manifests():
        capabilities = set(manifest.capabilities)
        for command in manifest.commands:
            capability = CAPABILITY_ACTIONS.get(command.action)
            if capability is None:
                problems.append(f"{manifest.id}: onbekende actie {command.action.value}")
            elif capability not in capabilities:
                problems.append(
                    f"{manifest.id}: actie {command.action.value} zonder capability "
                    f"{capability.value}"
                )
    assert problems == []


def test_battery_power_contracts_have_explicit_modes() -> None:
    for manifest in plugin_manifests():
        for command in manifest.commands:
            if command.action is CommandAction.SET_POWER:
                assert command.modes, f"{manifest.id}: SET_POWER mist modes"
                assert "setpoint" in command.modes, f"{manifest.id}: setpoint ontbreekt"


def test_plugin_manifest_ids_are_unique() -> None:
    manifests = plugin_manifests()
    ids = [manifest.id for manifest in manifests]
    assert len(ids) == len(set(ids))
