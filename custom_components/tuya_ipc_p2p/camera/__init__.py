"""Camera platform for tuya_ipc_p2p."""

from typing import TYPE_CHECKING, cast

from .live_camera import TuyaIpcP2pCamera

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
    """Set up one camera entity per configured camera."""
    data = entry.runtime_data
    async_add_entities(
        TuyaIpcP2pCamera(
            data.coordinator,
            camera,
            data.sessions[camera["device_id"]],
            data.stream_server,
        )
        for camera in cast("TuyaIpcP2pConfigData", entry.data)["cameras"]
    )
