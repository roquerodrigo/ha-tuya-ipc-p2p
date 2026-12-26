"""Form schema of the account."""

from typing import TYPE_CHECKING

import probatio
from homeassistant.const import (
    CONF_COUNTRY_CODE,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
)
from homeassistant.helpers import selector
from tuya_ipc_p2p_sdk import DEFAULT_REGION, REGIONS

if TYPE_CHECKING:
    from ..models import TuyaIpcP2pCredentials


def build_credentials_schema(
    known: TuyaIpcP2pCredentials | None = None,
) -> probatio.Schema:
    """Return the account form, optionally filled in, except for the password."""
    return probatio.Schema(
        {
            probatio.Required(
                CONF_EMAIL,
                default=known["email"] if known else probatio.UNDEFINED,
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL),
            ),
            probatio.Required(CONF_PASSWORD): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD),
            ),
            probatio.Required(
                CONF_COUNTRY_CODE,
                default=known["country_code"] if known else probatio.UNDEFINED,
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT),
            ),
            probatio.Required(
                CONF_REGION,
                default=known["region"] if known else DEFAULT_REGION,
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(REGIONS),
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="region",
                ),
            ),
        },
    )
