"""Constants for tuya_ipc_p2p."""

from datetime import timedelta
from logging import Logger, getLogger
from typing import Final

LOGGER: Logger = getLogger(__package__)

DOMAIN = "tuya_ipc_p2p"
ATTRIBUTION = "Data provided by the Tuya cloud"

CONF_KEEP_CONNECTED: Final = "keep_connected"
CONF_MOTION_SENSITIVITY: Final = "motion_sensitivity"

DEFAULT_SCAN_INTERVAL_SECONDS = 300
MIN_SCAN_INTERVAL_SECONDS = 60
FAILURE_GRACE_PERIOD = timedelta(minutes=5)

# Holding the session open means video and snapshots are ready the instant they
# are asked for. The cost is that these cameras serve one client at a time, so
# while it is on the vendor app cannot connect to them.
DEFAULT_KEEP_CONNECTED = True

DEFAULT_MOTION_SENSITIVITY = 6.0
MIN_MOTION_SENSITIVITY = 1.0
MAX_MOTION_SENSITIVITY = 60.0
