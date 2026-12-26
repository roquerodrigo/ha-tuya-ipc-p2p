"""Options persisted on the config entry."""

from typing import TypedDict


class TuyaIpcP2pOptionsData(TypedDict, total=False):
    """Options persisted on the config entry."""

    scan_interval: float
    keep_connected: bool
    motion_sensitivity: float
