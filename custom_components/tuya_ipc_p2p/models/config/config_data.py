"""Account persisted on the config entry."""

from typing import TYPE_CHECKING

from .credentials import TuyaIpcP2pCredentials

if TYPE_CHECKING:
    from .camera_config import TuyaIpcP2pCameraConfig


class TuyaIpcP2pConfigData(TuyaIpcP2pCredentials):
    """
    Account persisted on the config entry, with the cameras found on it.

    The camera list is persisted rather than rediscovered on every setup:
    discovery probes the IPC config API once per device on the account, which
    is too heavy to run on a restart. Re-running the flow's reconfigure step
    refreshes it.
    """

    cameras: list[TuyaIpcP2pCameraConfig]
