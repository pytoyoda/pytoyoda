"""Tests for pytoyoda.exceptions."""

import pytest

from pytoyoda.exceptions import (
    ToyotaActionNotSupportedError,
    ToyotaApiError,
    ToyotaLoginError,
    ToyotaLoginServerError,
)


def test_login_server_error_stores_status_and_message():
    err = ToyotaLoginServerError("service down", status_code=503)

    assert err.status_code == 503
    assert str(err) == "service down"


def test_login_server_error_is_caught_as_login_error():
    with pytest.raises(ToyotaLoginError):
        raise ToyotaLoginServerError("x", status_code=429)


def test_action_not_supported_is_api_error():
    assert issubclass(ToyotaActionNotSupportedError, ToyotaApiError)
