import copy
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from tuya_ipc_p2p_sdk import (
    TuyaDevice,
    TuyaIpcP2pAuthenticationError,
    TuyaIpcP2pConnectionError,
    TuyaIpcP2pProtocolError,
)

from custom_components.tuya_ipc_p2p.const import DOMAIN

from .conftest import CREDENTIALS, ENTRY_DATA, UNIQUE_ID, eventually
from .tuya_cloud import FakeCamera

NEW_CREDENTIALS = {**CREDENTIALS, "password": "new-password"}
OTHER_ACCOUNT = {**CREDENTIALS, "email": "someone@example.com"}
STARTS = pytest.mark.parametrize(
    "start", ["start_reauth_flow", "start_reconfigure_flow"]
)
ERRORS = pytest.mark.parametrize(
    ("exception", "error"),
    [
        (TuyaIpcP2pAuthenticationError("rejected"), "auth"),
        (TuyaIpcP2pConnectionError("timed out"), "connection"),
        (TuyaIpcP2pProtocolError("not JSON"), "unknown"),
    ],
)

pytestmark = pytest.mark.usefixtures("cloud")


async def _start_user_flow(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def _submit(hass, flow, user_input):
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def _unload_all(hass):
    for entry in hass.config_entries.async_entries(DOMAIN):
        await hass.config_entries.async_unload(entry.entry_id)


async def test_user_creates_the_entry_with_its_cameras(hass, cloud):
    cloud.other_devices = [TuyaDevice("plug-1", "Plug", "cz", "0" * 16)]
    flow = await _start_user_flow(hass)
    assert flow["type"] is FlowResultType.FORM
    assert flow["errors"] == {}
    result = await _submit(hass, flow, CREDENTIALS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == CREDENTIALS["email"]
    assert result["data"] == ENTRY_DATA
    assert result["result"].unique_id == UNIQUE_ID
    await _unload_all(hass)


@ERRORS
async def test_user_recovers_from_an_error(hass, cloud, exception, error):
    flow = await _start_user_flow(hass)
    cloud.login_error = exception
    result = await _submit(hass, flow, CREDENTIALS)
    assert result["errors"] == {"base": error}
    cloud.login_error = None
    result = await _submit(hass, flow, CREDENTIALS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await _unload_all(hass)


async def test_user_without_a_camera(hass, cloud):
    cloud.cameras = {}
    result = await _submit(hass, await _start_user_flow(hass), CREDENTIALS)
    assert result["errors"] == {"base": "no_cameras"}


async def test_user_aborts_on_a_configured_account(hass, config_entry):
    result = await _submit(hass, await _start_user_flow(hass), CREDENTIALS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize("login_error", [None, TuyaIpcP2pConnectionError("timed out")])
async def test_validation_releases_its_session(hass, cloud, config_entry, login_error):
    cloud.login_error = login_error
    with patch(
        "custom_components.tuya_ipc_p2p.config_flow.async_create_clientsession"
    ) as create:
        await _submit(hass, await _start_user_flow(hass), CREDENTIALS)
    create.assert_called_once_with(hass, auto_cleanup=False)
    create.return_value.detach.assert_called_once_with()


async def test_the_form_never_shows_the_stored_password(hass, config_entry):
    flow = await config_entry.start_reconfigure_flow(hass)
    known = {
        marker.schema: marker.default()
        for marker in flow["data_schema"].schema
        if callable(marker.default)
    }
    assert known == {
        key: value for key, value in CREDENTIALS.items() if key != "password"
    }


@STARTS
async def test_new_credentials_reload_a_loaded_entry_once(
    hass, loaded_entry, cloud, camera, start
):
    await eventually(lambda: camera.session)
    flow = await getattr(loaded_entry, start)(hass)
    polls = cloud.polls
    result = await _submit(hass, flow, NEW_CREDENTIALS)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] in ("reauth_successful", "reconfigure_successful")
    assert loaded_entry.data == {**ENTRY_DATA, "password": "new-password"}
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert cloud.polls == polls + 1
    # The camera refuses a second client, so the first one had to leave before.
    await eventually(lambda: camera.session)
    assert len(camera.sessions) == 2


@STARTS
async def test_the_credentials_of_another_account_are_refused(
    hass, loaded_entry, start
):
    flow = await getattr(loaded_entry, start)(hass)
    result = await _submit(hass, flow, OTHER_ACCOUNT)
    assert result["reason"] == "unique_id_mismatch"
    assert loaded_entry.data == ENTRY_DATA


@STARTS
@ERRORS
async def test_updating_recovers_from_an_error(
    hass, config_entry, cloud, start, exception, error
):
    flow = await getattr(config_entry, start)(hass)
    cloud.login_error = exception
    result = await _submit(hass, flow, NEW_CREDENTIALS)
    assert result["errors"] == {"base": error}
    cloud.login_error = None
    result = await _submit(hass, flow, NEW_CREDENTIALS)
    assert result["type"] is FlowResultType.ABORT
    await _unload_all(hass)


async def test_reauth_keeps_the_cameras_and_reconfigure_finds_them_again(
    hass, config_entry, cloud
):
    cloud.cameras = {"another": FakeCamera("another", "Doorbell", "another-key")}
    flow = await config_entry.start_reauth_flow(hass)
    await _submit(hass, flow, CREDENTIALS)
    assert config_entry.data == ENTRY_DATA

    flow = await config_entry.start_reconfigure_flow(hass)
    await _submit(hass, flow, CREDENTIALS)
    expected = copy.deepcopy(ENTRY_DATA)
    expected["cameras"] = [
        {"device_id": "another", "name": "Doorbell", "local_key": "another-key"}
    ]
    assert config_entry.data == expected
    await _unload_all(hass)
