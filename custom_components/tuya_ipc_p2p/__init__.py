"""Tuya IPC P2P integration for Home Assistant."""

from datetime import timedelta
from typing import TYPE_CHECKING, cast

from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.const import CONF_SCAN_INTERVAL, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TuyaIpcP2pApiClient
from .const import (
    CONF_KEEP_CONNECTED,
    CONF_MOTION_SENSITIVITY,
    DEFAULT_KEEP_CONNECTED,
    DEFAULT_MOTION_SENSITIVITY,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
)
from .coordinators import TuyaIpcP2pCameraStatesCoordinator
from .issues import TuyaIpcP2pCameraHealth, async_clear_camera_issues
from .models import TuyaIpcP2pData
from .streaming import (
    TuyaIpcP2pCameraSession,
    TuyaIpcP2pStreamServer,
    async_release_cameras,
)

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant
    from homeassistant.helpers.device_registry import AnyDeviceEntry

    from .models import (
        TuyaIpcP2pConfigData,
        TuyaIpcP2pConfigEntry,
        TuyaIpcP2pOptionsData,
    )

PLATFORMS: tuple[Platform, ...] = (Platform.BINARY_SENSOR, Platform.CAMERA)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TuyaIpcP2pConfigEntry,
) -> bool:
    """Set up Tuya IPC P2P from a config entry."""
    config = cast("TuyaIpcP2pConfigData", entry.data)
    options = cast("TuyaIpcP2pOptionsData", entry.options)
    client = TuyaIpcP2pApiClient(
        email=config["email"],
        password=config["password"],
        country_code=config["country_code"],
        region=config["region"],
        session=async_get_clientsession(hass),
    )
    entry.async_on_unload(client.async_close)
    sessions = {
        camera["device_id"]: TuyaIpcP2pCameraSession(
            hass,
            client.create_stream(
                device_id=camera["device_id"],
                local_key=camera["local_key"],
                motion_sensitivity=options.get(
                    CONF_MOTION_SENSITIVITY, DEFAULT_MOTION_SENSITIVITY
                ),
            ),
            number,
            keep_connected=options.get(CONF_KEEP_CONNECTED, DEFAULT_KEEP_CONNECTED),
        )
        for number, camera in enumerate(config["cameras"], 1)
    }
    stream_server = TuyaIpcP2pStreamServer(sessions, get_ffmpeg_manager(hass).binary)

    async def _async_release(_event: Event | None = None) -> None:
        """Release the cameras, also when stopping, which unloads no entry."""
        await async_release_cameras(sessions, stream_server)

    entry.async_on_unload(_async_release)
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_release)
    )
    coordinator = TuyaIpcP2pCameraStatesCoordinator(
        hass=hass,
        config_entry=entry,
        client=client,
        sessions=sessions,
        scan_interval=timedelta(
            seconds=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS),
        ),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = TuyaIpcP2pData(
        coordinator=coordinator, sessions=sessions, stream_server=stream_server
    )

    # A camera that has stopped answering offers comes back only when someone
    # power cycles it, so it is worth saying so where the user looks.
    for camera in config["cameras"]:
        health = TuyaIpcP2pCameraHealth(
            hass, entry, sessions[camera["device_id"]].stream, camera["name"]
        )
        entry.async_on_unload(health.async_watch())

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: TuyaIpcP2pConfigEntry,
) -> bool:
    """
    Unload a config entry.

    The cameras are released whether or not the platforms unload cleanly, and
    before this returns: a reload connects again right after it, and a camera that
    is still held refuses that connection.
    """
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    data = entry.runtime_data
    await async_release_cameras(data.sessions, data.stream_server)
    async_clear_camera_issues(hass, entry, data.sessions)
    return unloaded


async def async_reload_entry(
    hass: HomeAssistant,
    entry: TuyaIpcP2pConfigEntry,
) -> None:
    """Reload config entry."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant,  # noqa: ARG001 -- part of the signature Home Assistant calls
    entry: TuyaIpcP2pConfigEntry,
    device_entry: AnyDeviceEntry,
) -> bool:
    """
    Allow deleting cameras this entry no longer configures.

    Without this hook Home Assistant hides the "delete device" button, and a camera
    that left the account stays in the registry until the whole entry is deleted.

    A camera the entry still lists is refused, since the next setup would create it
    again. Rediscovering the account through the flow's reconfigure step is what
    removes one from the list.
    """
    config = cast("TuyaIpcP2pConfigData", entry.data)
    configured = {(DOMAIN, camera["device_id"]) for camera in config["cameras"]}
    return not device_entry.identifiers & configured
