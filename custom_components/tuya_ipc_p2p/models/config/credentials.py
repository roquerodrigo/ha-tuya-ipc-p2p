"""Credentials of a Tuya account."""

from typing import TypedDict


class TuyaIpcP2pCredentials(TypedDict):
    """What the user types into the account form."""

    email: str
    password: str
    country_code: str
    region: str
