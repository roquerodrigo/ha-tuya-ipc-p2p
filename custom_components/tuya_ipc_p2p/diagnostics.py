"""Diagnostics support for tuya_ipc_p2p."""

from typing import TYPE_CHECKING

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_NAME,
    CONF_PASSWORD,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .models import (
        TuyaIpcP2pCameraDiagnostics,
        TuyaIpcP2pCameraState,
        TuyaIpcP2pConfigEntry,
        TuyaIpcP2pDiagnosticsPayload,
    )
    from .streaming import TuyaIpcP2pCameraSession

# The local key encrypts the signaling and derives the login on the camera, so
# it belongs in a dump no more than the password does.
TO_REDACT: frozenset[str] = frozenset(
    {
        CONF_COUNTRY_CODE,
        CONF_DEVICE_ID,
        CONF_EMAIL,
        CONF_NAME,
        CONF_PASSWORD,
        "local_key",
    }
)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001 -- part of the signature Home Assistant calls
    entry: TuyaIpcP2pConfigEntry,
) -> TuyaIpcP2pDiagnosticsPayload:
    """
    Return diagnostics without the entry title, which is the email of the account.

    The cameras are in the order of the entry, which is also their number in the
    log. The diagnostics are also asked for when the setup failed, and the runtime
    data only exists on a loaded entry.
    """
    cameras = None
    if entry.state is ConfigEntryState.LOADED:
        data = entry.runtime_data
        cameras = [
            _describe_camera(session, data.coordinator.data.get(device_id))
            for device_id, session in data.sessions.items()
        ]
    return {
        "entry": {
            "version": entry.version,
            "domain": entry.domain,
            "data": async_redact_data(entry.data, TO_REDACT),
            "options": async_redact_data(entry.options, TO_REDACT),
        },
        "cameras": cameras,
    }


def _describe_camera(
    session: TuyaIpcP2pCameraSession, state: TuyaIpcP2pCameraState | None
) -> TuyaIpcP2pCameraDiagnostics:
    """Return what the account and the stream know about one camera."""
    stream = session.stream
    return {
        "listed": state is not None,
        "online": state.online if state else None,
        "running": stream.running,
        "streaming": stream.streaming,
        "needs_power_cycle": stream.needs_power_cycle,
        "motion_detected": stream.motion_detected,
        "viewer_count": session.viewer_count,
        "last_frame_bytes": (
            len(stream.last_frame) if stream.last_frame is not None else None
        ),
    }
