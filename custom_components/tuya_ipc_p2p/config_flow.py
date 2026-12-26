"""Config flow for tuya_ipc_p2p."""

from typing import TYPE_CHECKING, cast

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util import slugify

from .api import (
    TuyaIpcP2pApiClient,
    TuyaIpcP2pApiClientAuthenticationError,
    TuyaIpcP2pApiClientCommunicationError,
    TuyaIpcP2pApiClientError,
)
from .const import DOMAIN, LOGGER
from .flows import TuyaIpcP2pOptionsFlow, build_credentials_schema

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .models import (
        TuyaIpcP2pCameraConfig,
        TuyaIpcP2pConfigData,
        TuyaIpcP2pConfigEntry,
        TuyaIpcP2pCredentials,
    )


class TuyaIpcP2pFlowHandler(ConfigFlow, domain=DOMAIN):
    """Config flow for Tuya IPC P2P."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with nothing discovered."""
        self._cameras: list[TuyaIpcP2pCameraConfig] = []

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: TuyaIpcP2pConfigEntry,  # noqa: ARG004 -- part of the signature Home Assistant calls
    ) -> TuyaIpcP2pOptionsFlow:
        """Return the options flow handler."""
        return TuyaIpcP2pOptionsFlow()

    # Home Assistant declares ``dict[str, Any] | None`` for the input of the
    # steps; the narrower type is what the form schema guarantees.
    async def async_step_user(  # type: ignore[override]
        self,
        user_input: TuyaIpcP2pCredentials | None = None,
    ) -> ConfigFlowResult:
        """Collect the account, then discover the cameras it can stream."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_validate(user_input, discover=True)
            if not errors:
                await self.async_set_unique_id(slugify(user_input["email"]))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user_input["email"],
                    data={**user_input, "cameras": self._cameras},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=build_credentials_schema(user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self,
        entry_data: Mapping[str, str],  # noqa: ARG002 -- part of the signature Home Assistant calls
    ) -> ConfigFlowResult:
        """Start reauthentication after the cloud rejected the credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: TuyaIpcP2pCredentials | None = None,
    ) -> ConfigFlowResult:
        """
        Ask for new credentials, keeping the cameras already configured.

        Re-authenticating is not the moment to re-run discovery: it probes the
        IPC config API once per device on the account, and the cameras have not
        changed just because the password did.
        """
        return await self._async_update_account(
            "reauth_confirm", self._get_reauth_entry(), user_input, discover=False
        )

    async def async_step_reconfigure(
        self,
        user_input: TuyaIpcP2pCredentials | None = None,
    ) -> ConfigFlowResult:
        """Edit the account and refresh the camera list from it."""
        return await self._async_update_account(
            "reconfigure", self._get_reconfigure_entry(), user_input, discover=True
        )

    async def _async_update_account(
        self,
        step_id: str,
        entry: TuyaIpcP2pConfigEntry,
        user_input: TuyaIpcP2pCredentials | None,
        *,
        discover: bool,
    ) -> ConfigFlowResult:
        """Show the account form and update the entry once the account works."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_validate(user_input, discover=discover)
            if not errors:
                await self.async_set_unique_id(slugify(user_input["email"]))
                self._abort_if_unique_id_mismatch()
                found = {"cameras": self._cameras} if discover else {}
                return self.async_update_reload_and_abort(
                    entry, data_updates={**user_input, **found}
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=build_credentials_schema(
                user_input or cast("TuyaIpcP2pConfigData", entry.data)
            ),
            errors=errors,
        )

    async def _async_validate(
        self, user_input: TuyaIpcP2pCredentials, *, discover: bool
    ) -> dict[str, str]:
        """Test the account and return the form errors, empty on success."""
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        client = TuyaIpcP2pApiClient(
            email=user_input["email"],
            password=user_input["password"],
            country_code=user_input["country_code"],
            region=user_input["region"],
            session=session,
        )
        try:
            await client.async_verify_credentials()
            if discover:
                self._cameras = await client.async_discover_cameras()
        except TuyaIpcP2pApiClientAuthenticationError as exception:
            LOGGER.debug("Credentials rejected: %s", exception)
            return {"base": "auth"}
        except TuyaIpcP2pApiClientCommunicationError as exception:
            LOGGER.debug("Tuya cloud unreachable: %s", exception)
            return {"base": "connection"}
        except TuyaIpcP2pApiClientError:
            LOGGER.exception("Failed to validate the account")
            return {"base": "unknown"}
        finally:
            session.detach()
        if discover and not self._cameras:
            return {"base": "no_cameras"}
        return {}
