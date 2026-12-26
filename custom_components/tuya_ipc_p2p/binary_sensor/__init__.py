"""Binary sensor platform for tuya_ipc_p2p."""

from typing import TYPE_CHECKING, cast

from .motion_binary_sensor import TuyaIpcP2pMotionBinarySensor

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from ..models import TuyaIpcP2pConfigData, TuyaIpcP2pConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001 -- part of the signature Home Assistant calls
    entry: TuyaIpcP2pConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one motion sensor per configured camera."""
    data = entry.runtime_data
    async_add_entities(
        TuyaIpcP2pMotionBinarySensor(
            data.coordinator, camera, data.sessions[camera["device_id"]]
        )
        for camera in cast("TuyaIpcP2pConfigData", entry.data)["cameras"]
    )
