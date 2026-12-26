"""Runtime data stored on the config entry."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.config_entries import ConfigEntry

    from ..coordinators import TuyaIpcP2pCameraStatesCoordinator
    from ..streaming import TuyaIpcP2pCameraSession, TuyaIpcP2pStreamServer


@dataclass(frozen=True, slots=True)
class TuyaIpcP2pData:
    """
    What a loaded entry of Tuya IPC P2P holds.

    ``sessions`` has one per configured camera, keyed by device id. They live
    here rather than on the entities because the camera and the motion sensor of
    one device read the same stream, which the stream server also serves.
    """

    coordinator: TuyaIpcP2pCameraStatesCoordinator
    sessions: Mapping[str, TuyaIpcP2pCameraSession]
    stream_server: TuyaIpcP2pStreamServer


type TuyaIpcP2pConfigEntry = ConfigEntry[TuyaIpcP2pData]
