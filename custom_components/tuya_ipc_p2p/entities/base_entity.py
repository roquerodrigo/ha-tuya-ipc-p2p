"""Base entity for tuya_ipc_p2p."""

from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from ..const import ATTRIBUTION, DOMAIN
from ..coordinators import TuyaIpcP2pCameraStatesCoordinator

if TYPE_CHECKING:
    from ..models import TuyaIpcP2pCameraConfig, TuyaIpcP2pCameraState
    from ..streaming import TuyaIpcP2pCameraSession


class TuyaIpcP2pEntity(CoordinatorEntity[TuyaIpcP2pCameraStatesCoordinator]):
    """Base entity for one Tuya IPC camera, which follows the state of its stream."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TuyaIpcP2pCameraStatesCoordinator,
        camera: TuyaIpcP2pCameraConfig,
        session: TuyaIpcP2pCameraSession,
    ) -> None:
        """Bind the entity to one camera of the account."""
        super().__init__(coordinator)
        self._camera = camera
        self._camera_session = session

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device of this camera."""
        state = self._camera_state
        return DeviceInfo(
            identifiers={(DOMAIN, self._camera["device_id"])},
            name=state.name if state else self._camera["name"],
            manufacturer="Tuya",
            model="IPC camera (native P2P)",
            serial_number=self._camera["device_id"],
        )

    @property
    def available(self) -> bool:
        """
        Return whether the camera is reachable.

        A camera the account reports as offline stays unavailable even while
        the coordinator itself is healthy: nothing this integration does can
        bring a session up against hardware that is not on the network.
        """
        state = self._camera_state
        return super().available and state is not None and state.online

    @property
    def _camera_state(self) -> TuyaIpcP2pCameraState | None:
        """What the last poll knew about this camera, if the account listed it."""
        return self.coordinator.data.get(self._camera["device_id"])

    async def async_added_to_hass(self) -> None:
        """Write the state whenever the stream reports a change."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._camera_session.stream.add_state_listener(self.async_write_ha_state)
        )
