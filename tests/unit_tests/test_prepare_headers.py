"""Tests for Controller._prepare_headers()."""

from datetime import datetime, timedelta, timezone

from pytoyoda.const import CLIENT_OS_NAME, CLIENT_VERSION
from pytoyoda.controller import Controller, TokenInfo
from pytoyoda.utils.helpers import generate_hmac_sha256

VALID_USERNAME = "user@example.com"
VALID_PASSWORD = "securepassword123"


def _controller_with_valid_token(**kwargs) -> Controller:
    controller = Controller(username=VALID_USERNAME, password=VALID_PASSWORD, **kwargs)
    controller._token_info = TokenInfo(
        access_token="access-token",
        refresh_token="refresh-token",
        uuid="test-uuid",
        expiration=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    return controller


def test_prepare_headers_includes_x_user_region():
    """x-user-region must mirror x-region on every request.

    Suzuki-badged DCM24 vehicles (Urban Cruiser BEV) reject remote-service
    calls (e.g. POST /v2/remote/climate-control) with CTP-GENERIC-40017
    "Missing header x-user-region" unless this header is present. See
    https://github.com/pytoyoda/ha_toyota/issues/355.
    """
    controller = _controller_with_valid_token()

    headers = controller._prepare_headers()

    assert "x-user-region" in headers
    assert headers["x-user-region"] == headers["x-region"]


def test_prepare_headers_x_user_region_present_with_vin_and_extra_headers():
    controller = _controller_with_valid_token()

    headers = controller._prepare_headers(
        vin="TESTVIN1234567890", additional_headers={"x-foo": "bar"}
    )

    assert headers["x-user-region"] == headers["x-region"]
    assert headers["vin"] == "TESTVIN1234567890"
    assert headers["x-foo"] == "bar"


def test_prepare_headers_includes_x_osname():
    """The gateway rejects any request without x-osname since 2026-12-16.

    APIGW-403 "Missing required field: x-osname". See
    https://github.com/pytoyoda/pytoyoda/issues/378.
    """
    controller = _controller_with_valid_token()

    headers = controller._prepare_headers()

    assert headers["x-osname"] == CLIENT_OS_NAME


def test_prepare_headers_client_ref_matches_app_version():
    """x-client-ref is keyed on the same version that x-appversion announces.

    The gateway rejects outdated app versions ("2.14.0 is not allowed"), so the
    version is bumped in one place and both headers must follow it.
    """
    controller = _controller_with_valid_token()

    headers = controller._prepare_headers()

    assert headers["x-appversion"] == CLIENT_VERSION
    assert headers["x-client-ref"] == generate_hmac_sha256(
        CLIENT_VERSION, controller._uuid
    )


def test_prepare_headers_client_version_override_keeps_headers_consistent():
    controller = _controller_with_valid_token(
        client_version="9.9.9", client_os_name="iOS"
    )

    headers = controller._prepare_headers()

    assert headers["x-appversion"] == "9.9.9"
    assert headers["x-osname"] == "iOS"
    assert headers["x-client-ref"] == generate_hmac_sha256("9.9.9", controller._uuid)


def test_prepare_headers_client_version_from_env(monkeypatch):
    monkeypatch.setenv("PYTOYODA_CLIENT_VERSION", "8.8.8")
    monkeypatch.setenv("PYTOYODA_CLIENT_OS_NAME", "iOS")

    headers = _controller_with_valid_token()._prepare_headers()

    assert headers["x-appversion"] == "8.8.8"
    assert headers["x-osname"] == "iOS"


def test_prepare_headers_constructor_argument_beats_env(monkeypatch):
    monkeypatch.setenv("PYTOYODA_CLIENT_VERSION", "8.8.8")

    headers = _controller_with_valid_token(client_version="7.7.7")._prepare_headers()

    assert headers["x-appversion"] == "7.7.7"
