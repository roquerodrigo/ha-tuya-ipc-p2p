"""Name of the device of each camera."""

from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr

from ..const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant

    from ..models import TuyaIpcP2pCameraState, TuyaIpcP2pConfigEntry


def async_update_device_names(
    hass: HomeAssistant,
    entry: TuyaIpcP2pConfigEntry,
    states: Mapping[str, TuyaIpcP2pCameraState],
) -> None:
    """Give each device the name its camera has in the account now."""
    registry = dr.async_get(hass)
    for device_id, state in states.items():
        device = registry.async_get_device_by_identifier(
            (DOMAIN, device_id), entry.entry_id
        )
        if device is not None:
            registry.async_update_device(device.id, name=state.name)
