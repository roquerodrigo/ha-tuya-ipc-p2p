"""Motion seen by a camera."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from ..entities import TuyaIpcP2pEntity


class TuyaIpcP2pMotionBinarySensor(TuyaIpcP2pEntity, BinarySensorEntity):
    """
    Motion derived from the frames the camera already sends.

    These cameras report no motion of their own, so it is read out of how much
    each JPEG differs in size from the one before it — a direct measure of how
    much the scene changed, since a JPEG is only as large as its content is
    complex. It is an indirect signal, and it cannot tell a cat from the lights
    coming on.

    Motion is read from the frames a session delivers, so it only reports while
    the camera is connected. With **Keep connected** off, that is only while
    something is watching.
    """

    _attr_device_class = BinarySensorDeviceClass.MOTION
    _attr_translation_key = "motion"

    @property
    def unique_id(self) -> str:
        """Return a unique id derived from the Tuya device id."""
        return f"{self._camera['device_id']}_motion"

    @property
    def available(self) -> bool:
        """
        Return whether the motion state means anything right now.

        Nothing can be said about motion while no session is delivering
        frames, so the sensor is unavailable rather than reporting "clear".
        """
        return super().available and self._camera_session.stream.streaming

    @property
    def is_on(self) -> bool:
        """Return whether the frames currently look like something is moving."""
        return self._camera_session.stream.motion_detected

    @property
    def icon(self) -> str:
        """Return an icon that follows the motion."""
        return "mdi:motion-sensor" if self.is_on else "mdi:motion-sensor-off"
