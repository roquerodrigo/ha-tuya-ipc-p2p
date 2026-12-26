"""Coordinator that polls what the account knows about its cameras."""

from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)
from homeassistant.util import dt as dt_util

from ..api import (
    TuyaIpcP2pApiClientAuthenticationError,
    TuyaIpcP2pApiClientCommunicationError,
    TuyaIpcP2pApiClientError,
)
from ..const import DOMAIN, FAILURE_GRACE_PERIOD, LOGGER

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime, timedelta

    from homeassistant.core import HomeAssistant

    from ..api import TuyaIpcP2pApiClient
    from ..models import TuyaIpcP2pCameraState, TuyaIpcP2pConfigEntry
    from ..streaming import TuyaIpcP2pCameraSession


class TuyaIpcP2pCameraStatesCoordinator(
    DataUpdateCoordinator["Mapping[str, TuyaIpcP2pCameraState]"]
):
    """
    Poll the account for what the cameras look like from the cloud.

    The video path does not go through here at all: the streams supervise
    themselves and push their frames. This poll only refreshes the name, the
    online flag and the local key of each configured camera.
    """

    config_entry: TuyaIpcP2pConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: TuyaIpcP2pConfigEntry,
        client: TuyaIpcP2pApiClient,
        sessions: Mapping[str, TuyaIpcP2pCameraSession],
        scan_interval: timedelta,
    ) -> None:
        """Bind the coordinator to the cameras of the entry."""
        super().__init__(
            hass=hass,
            logger=LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=scan_interval,
            always_update=False,
        )
        self._client = client
        self._sessions = sessions
        self._first_failure_at: datetime | None = None

    async def _async_update_data(self) -> Mapping[str, TuyaIpcP2pCameraState]:
        """Fetch the device list, tolerating outages shorter than the grace period."""
        try:
            states = await self._client.async_camera_states(frozenset(self._sessions))
        except TuyaIpcP2pApiClientAuthenticationError as exception:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_auth",
            ) from exception
        except TuyaIpcP2pApiClientError as exception:
            return self._last_known_or_raise(exception)
        self._first_failure_at = None
        LOGGER.debug(
            "The account lists %s of %s cameras, %s online",
            len(states),
            len(self._sessions),
            sum(state.online for state in states.values()),
        )
        for device_id, state in states.items():
            self._sessions[device_id].adopt_local_key(state.local_key)
        return states

    def _last_known_or_raise(
        self, exception: TuyaIpcP2pApiClientError
    ) -> Mapping[str, TuyaIpcP2pCameraState]:
        """
        Serve the last known states while the outage is short.

        A single failed poll of a cloud API is usually a blip, and raising at
        once would mark every entity unavailable, break the automations that read
        them and undo itself one poll later. Before the first successful refresh
        there is nothing to serve, and an authentication error never gets here.
        """
        now = dt_util.utcnow()
        if self._first_failure_at is None:
            self._first_failure_at = now
        last_known: Mapping[str, TuyaIpcP2pCameraState] | None = self.data
        if (
            last_known is not None
            and now - self._first_failure_at < FAILURE_GRACE_PERIOD
        ):
            LOGGER.debug("Serving the last known camera states: %s", exception)
            return last_known
        # An unreachable cloud is logged as information, anything else as an error.
        failure = (
            UpdateFailedUnreachable
            if isinstance(exception, TuyaIpcP2pApiClientCommunicationError)
            else UpdateFailed
        )
        raise failure(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(exception)},
        ) from exception
