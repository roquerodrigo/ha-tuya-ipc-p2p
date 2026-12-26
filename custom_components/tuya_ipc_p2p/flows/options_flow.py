"""Options flow for tuya_ipc_p2p."""

from typing import TYPE_CHECKING, cast

import probatio
from homeassistant.config_entries import ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.helpers import selector

from ..const import (
    CONF_KEEP_CONNECTED,
    CONF_MOTION_SENSITIVITY,
    DEFAULT_KEEP_CONNECTED,
    DEFAULT_MOTION_SENSITIVITY,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    MAX_MOTION_SENSITIVITY,
    MIN_MOTION_SENSITIVITY,
    MIN_SCAN_INTERVAL_SECONDS,
)

if TYPE_CHECKING:
    from ..models import TuyaIpcP2pOptionsData


class TuyaIpcP2pOptionsFlow(OptionsFlowWithReload):
    """Edit the options and reload the entry when they change."""

    async def async_step_init(
        self,
        user_input: TuyaIpcP2pOptionsData | None = None,
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = cast("TuyaIpcP2pOptionsData", self.config_entry.options)
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_KEEP_CONNECTED,
                        default=options.get(
                            CONF_KEEP_CONNECTED, DEFAULT_KEEP_CONNECTED
                        ),
                    ): selector.BooleanSelector(),
                    probatio.Required(
                        CONF_MOTION_SENSITIVITY,
                        default=options.get(
                            CONF_MOTION_SENSITIVITY, DEFAULT_MOTION_SENSITIVITY
                        ),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=MIN_MOTION_SENSITIVITY,
                            max=MAX_MOTION_SENSITIVITY,
                            step=0.5,
                            mode=selector.NumberSelectorMode.BOX,
                        ),
                    ),
                    probatio.Required(
                        CONF_SCAN_INTERVAL,
                        default=options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS
                        ),
                    ): probatio.All(
                        selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=MIN_SCAN_INTERVAL_SECONDS,
                                step=10,
                                unit_of_measurement="s",
                                mode=selector.NumberSelectorMode.BOX,
                            ),
                        ),
                        probatio.Coerce(int),
                    ),
                },
            ),
        )
