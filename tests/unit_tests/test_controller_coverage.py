"""Additional tests for pytoyoda.controller: auth flow, tokens, request edge cases."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import jwt
import pytest

import pytoyoda.controller as controller_module
from pytoyoda.const import (
    SUBARU_ACCESS_TOKEN_URL,
    SUBARU_CLIENT_ID,
    TOYOTA_CLIENT_ID,
)
from pytoyoda.controller import (
    Controller,
    TokenInfo,
    _is_transient_status,
    _login_failure,
)
from pytoyoda.exceptions import (
    ToyotaApiError,
    ToyotaInternalError,
    ToyotaInvalidUsernameError,
    ToyotaLoginError,
    ToyotaLoginServerError,
)

USER = "coverage-user@example.com"
PASSWORD = "dummy-password"  # noqa: S105


@pytest.fixture(autouse=True)
def _clean_token_cache():
    """Keep the class-level token cache isolated between tests."""
    saved = dict(Controller._TOKEN_CACHE)
    Controller._TOKEN_CACHE.clear()
    yield
    Controller._TOKEN_CACHE.clear()
    Controller._TOKEN_CACHE.update(saved)


def _make(**kwargs) -> Controller:
    return Controller(username=USER, password=PASSWORD, **kwargs)


def _valid_token_info(**kwargs) -> TokenInfo:
    values = {
        "access_token": "access",
        "refresh_token": "refresh",
        "uuid": "uuid-1",
        "expiration": datetime.now(UTC) + timedelta(hours=1),
    }
    values.update(kwargs)
    return TokenInfo(**values)


def _response(status=200, json=None, headers=None, text=None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status
    resp.text = text if text is not None else "body"
    resp.headers = headers or {}
    resp.json.return_value = json
    return resp


@pytest.fixture(autouse=True)
def _no_response_logging(monkeypatch):
    """Mock responses are not real httpx responses; skip the log formatter."""
    monkeypatch.setattr(controller_module, "format_httpx_response", lambda _r: "log")


def _token_payload(audience="aud", uuid="uuid-from-jwt"):
    id_token = jwt.encode({"uuid": uuid, "aud": audience}, "k" * 32, algorithm="HS256")
    return {
        "access_token": "new-access",
        "id_token": id_token,
        "refresh_token": "new-refresh",
        "expires_in": 3600,
    }


# --- helper functions -------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected"),
    [(200, False), (302, False), (400, False), (429, True), (500, True), (503, True)],
)
def test_is_transient_status(status, expected):
    assert _is_transient_status(status) is expected


def test_login_failure_transient_is_server_error():
    err = _login_failure("Oops", _response(status=503, text="down"))
    assert isinstance(err, ToyotaLoginServerError)
    assert err.status_code == 503
    assert "Oops 503, down." in str(err)


def test_login_failure_client_error_is_plain_login_error():
    err = _login_failure("Oops", _response(status=401, text="nope"))
    assert type(err) is ToyotaLoginError
    assert "Oops 401, nope." in str(err)


# --- construction and properties -------------------------------------------


def test_init_toyota_vs_subaru_config():
    toyota = _make(brand="T")
    subaru = _make(brand="S")

    assert toyota._oauth_client_id == TOYOTA_CLIENT_ID
    assert subaru._oauth_client_id == SUBARU_CLIENT_ID
    assert subaru._access_token_url == httpx.URL(SUBARU_ACCESS_TOKEN_URL)


def test_init_loads_token_from_cache():
    info = _valid_token_info()
    Controller._TOKEN_CACHE[USER] = info

    assert _make()._token_info is info


def test_token_properties_without_token():
    c = _make()
    assert c._token is None
    assert c._refresh_token is None
    assert c._uuid is None
    assert c._token_expiration is None
    assert c._is_token_valid() is False


def test_token_properties_with_token():
    info = _valid_token_info()
    c = _make()
    c._token_info = info

    assert c._token == "access"
    assert c._refresh_token == "refresh"
    assert c._uuid == "uuid-1"
    assert c._token_expiration == info.expiration
    assert c._is_token_valid() is True


def test_expired_token_is_invalid():
    c = _make()
    c._token_info = _valid_token_info(expiration=datetime.now(UTC) - timedelta(1))
    assert c._is_token_valid() is False


# --- login / update_token ---------------------------------------------------


@pytest.mark.asyncio
async def test_login_skips_update_when_token_valid():
    c = _make()
    c._token_info = _valid_token_info()
    c._update_token = AsyncMock()

    await c.login()

    c._update_token.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_updates_when_no_token():
    c = _make()
    c._update_token = AsyncMock()

    await c.login()

    c._update_token.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_token_noop_when_valid():
    c = _make()
    c._token_info = _valid_token_info()
    c._refresh_tokens = AsyncMock()
    c._authenticate = AsyncMock()

    await c._update_token()

    c._refresh_tokens.assert_not_awaited()
    c._authenticate.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_token_refresh_success_skips_authenticate():
    c = _make()
    c._token_info = _valid_token_info(expiration=datetime.now(UTC) - timedelta(1))
    c._refresh_tokens = AsyncMock()
    c._authenticate = AsyncMock()

    await c._update_token()

    c._refresh_tokens.assert_awaited_once()
    c._authenticate.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_token_refresh_failure_falls_back_to_authenticate():
    c = _make()
    c._token_info = _valid_token_info(expiration=datetime.now(UTC) - timedelta(1))
    c._refresh_tokens = AsyncMock(side_effect=ToyotaLoginError("refresh failed"))
    c._authenticate = AsyncMock()

    await c._update_token()

    c._authenticate.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_token_without_refresh_token_authenticates():
    c = _make()
    c._refresh_tokens = AsyncMock()
    c._authenticate = AsyncMock()

    await c._update_token()

    c._refresh_tokens.assert_not_awaited()
    c._authenticate.assert_awaited_once()


# --- ssl context and http client -------------------------------------------


@pytest.mark.asyncio
async def test_get_ssl_context_is_built_once(monkeypatch):
    calls = []
    sentinel = object()

    def fake_create():
        calls.append(1)
        return sentinel

    monkeypatch.setattr(httpx, "create_ssl_context", fake_create)
    c = _make()

    first = await c._get_ssl_context()
    second = await c._get_ssl_context()

    assert first is second is sentinel
    assert calls == [1]


@pytest.mark.asyncio
async def test_get_http_client_uses_timeout_and_ssl(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            captured["closed"] = True

    monkeypatch.setattr(controller_module, "AsyncCacheClient", FakeClient)
    c = _make(timeout=7)
    c._ssl_ctx = "ctx"

    async with c._get_http_client() as client:
        assert isinstance(client, FakeClient)

    assert captured["timeout"] == 7
    assert captured["verify"] == "ctx"
    assert captured["closed"] is True


def _patch_client(controller, client):
    @asynccontextmanager
    async def fake():
        yield client

    controller._get_http_client = fake


# --- _authenticate ----------------------------------------------------------


@pytest.mark.asyncio
async def test_authenticate_runs_full_flow():
    c = _make()
    client = object()
    _patch_client(c, client)
    c._perform_authentication = AsyncMock(return_value={"tokenId": "tid"})
    c._perform_authorization = AsyncMock(return_value=["code"])
    c._retrieve_tokens = AsyncMock(return_value={"x": 1})
    c._update_tokens = MagicMock()

    await c._authenticate()

    c._perform_authentication.assert_awaited_once_with(client)
    c._perform_authorization.assert_awaited_once_with(client, "tid")
    c._retrieve_tokens.assert_awaited_once_with(client, ["code"])
    c._update_tokens.assert_called_once_with({"x": 1})


# --- _perform_authentication ------------------------------------------------


def _callbacks():
    return {
        "callbacks": [
            {
                "type": "NameCallback",
                "output": [{"value": "User Name"}],
                "input": [{"value": ""}],
            },
            {
                "type": "NameCallback",
                "output": [{"value": "Something else"}],
                "input": [{"value": ""}],
            },
            {"type": "PasswordCallback", "input": [{"value": ""}]},
            {"type": "TextOutputCallback", "output": [{"value": "Other message"}]},
        ]
    }


@pytest.mark.asyncio
async def test_perform_authentication_fills_callbacks_until_token():
    c = _make()
    client = MagicMock()
    step1 = _callbacks()
    client.post = AsyncMock(
        side_effect=[
            _response(json=step1),
            _response(json={"tokenId": "tid"}),
        ]
    )

    data = await c._perform_authentication(client)

    assert data == {"tokenId": "tid"}
    assert client.post.await_count == 2
    # The second request carries the credentials filled into the callbacks.
    sent = client.post.await_args_list[1].kwargs["json"]
    assert sent["callbacks"][0]["input"][0]["value"] == USER
    assert sent["callbacks"][1]["input"][0]["value"] == ""
    assert sent["callbacks"][2]["input"][0]["value"] == PASSWORD
    assert client.post.await_args_list[0].kwargs["json"] == {}


@pytest.mark.asyncio
async def test_perform_authentication_user_not_found():
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(
        return_value=_response(
            json={
                "callbacks": [
                    {
                        "type": "TextOutputCallback",
                        "output": [{"value": "User Not Found"}],
                    }
                ]
            }
        )
    )

    with pytest.raises(ToyotaInvalidUsernameError, match="User Not Found"):
        await c._perform_authentication(client)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exc"),
    [(401, ToyotaLoginError), (502, ToyotaLoginServerError)],
)
async def test_perform_authentication_bad_status(status, exc):
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(return_value=_response(status=status))

    with pytest.raises(exc, match="Authentication Failed"):
        await c._perform_authentication(client)


@pytest.mark.asyncio
async def test_perform_authentication_gives_up_after_ten_attempts():
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(return_value=_response(json={"authId": "a"}))

    with pytest.raises(ToyotaLoginError, match="multiple attempts"):
        await c._perform_authentication(client)

    assert client.post.await_count == 10


# --- _perform_authorization -------------------------------------------------


@pytest.mark.asyncio
async def test_perform_authorization_returns_code():
    c = _make()
    client = MagicMock()
    client.get = AsyncMock(
        return_value=_response(
            status=302, headers={"location": "https://x.test/cb?code=abc&state=1"}
        )
    )

    code = await c._perform_authorization(client, "tid")

    assert code == ["abc"]
    assert client.get.await_args.kwargs["headers"] == {
        "cookie": "iPlanetDirectoryPro=tid"
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exc"),
    [(200, ToyotaLoginError), (429, ToyotaLoginServerError)],
)
async def test_perform_authorization_bad_status(status, exc):
    c = _make()
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(status=status))

    with pytest.raises(exc, match="Authorization failed"):
        await c._perform_authorization(client, "tid")


# --- _retrieve_tokens / _refresh_tokens -------------------------------------


@pytest.mark.asyncio
async def test_retrieve_tokens_success():
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(return_value=_response(json={"access_token": "a"}))

    result = await c._retrieve_tokens(client, ["code"])

    assert result == {"access_token": "a"}
    data = client.post.await_args.kwargs["data"]
    assert data["grant_type"] == "authorization_code"
    assert data["code"] == ["code"]
    assert data["client_id"] == TOYOTA_CLIENT_ID


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exc"),
    [(400, ToyotaLoginError), (500, ToyotaLoginServerError)],
)
async def test_retrieve_tokens_bad_status(status, exc):
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(return_value=_response(status=status))

    with pytest.raises(exc, match="Token retrieval failed"):
        await c._retrieve_tokens(client, ["code"])


@pytest.mark.asyncio
async def test_refresh_tokens_success_updates_tokens():
    c = _make()
    c._token_info = _valid_token_info()
    client = MagicMock()
    payload = _token_payload()
    client.post = AsyncMock(return_value=_response(json=payload))
    _patch_client(c, client)

    await c._refresh_tokens()

    data = client.post.await_args.kwargs["data"]
    assert data["grant_type"] == "refresh_token"
    assert data["refresh_token"] == "refresh"
    assert c._token == "new-access"
    assert c._uuid == "uuid-from-jwt"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exc"),
    [(400, ToyotaLoginError), (503, ToyotaLoginServerError)],
)
async def test_refresh_tokens_bad_status(status, exc):
    c = _make()
    client = MagicMock()
    client.post = AsyncMock(return_value=_response(status=status))
    _patch_client(c, client)

    with pytest.raises(exc, match="Token refresh failed"):
        await c._refresh_tokens()


# --- _update_tokens ---------------------------------------------------------


def test_update_tokens_missing_fields():
    c = _make()

    with pytest.raises(ToyotaLoginError, match="id_token, expires_in"):
        c._update_tokens({"access_token": "a", "refresh_token": "r"})


def test_update_tokens_stores_and_caches():
    c = _make()
    before = datetime.now(UTC)

    c._update_tokens(_token_payload(audience=c._jwt_audience))

    info = c._token_info
    assert info.access_token == "new-access"
    assert info.refresh_token == "new-refresh"
    assert info.uuid == "uuid-from-jwt"
    assert before + timedelta(seconds=3590) < info.expiration
    assert Controller._TOKEN_CACHE[USER] is info


# --- request_raw ------------------------------------------------------------


def _with_client(handler, **kwargs) -> Controller:
    c = _make(**kwargs)
    c._token_info = _valid_token_info()
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return c


@pytest.mark.asyncio
async def test_request_raw_invalid_method():
    c = _make()

    with pytest.raises(ToyotaInternalError, match="Invalid request method"):
        await c.request_raw("PATCH", "/x")


@pytest.mark.asyncio
async def test_request_raw_refreshes_invalid_token():
    c = _make()
    c._update_token = AsyncMock(
        side_effect=lambda: setattr(c, "_token_info", _valid_token_info())
    )
    c._client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    )

    resp = await c.request_raw("GET", "/x")

    c._update_token.assert_awaited_once()
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_request_raw_lazily_builds_client(monkeypatch):
    c = _make()
    c._token_info = _valid_token_info()
    c._ssl_ctx = "ctx"
    built = {}

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            built.update(kwargs)

        async def request(self, *_a, **_k):
            return httpx.Response(202, json={})

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    resp = await c.request_raw("POST", "/x", body={"a": 1})

    assert resp.status_code == 202
    assert built == {"timeout": 60, "verify": "ctx"}
    assert isinstance(c._client, FakeAsyncClient)


@pytest.mark.asyncio
async def test_request_raw_sends_request_details():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["vin"] = request.headers["vin"]
        seen["extra"] = request.headers["x-extra"]
        return httpx.Response(200, json={"ok": 1})

    c = _with_client(handler)

    await c.request_raw(
        "GET", "/ep", vin="V1", params={"p": "1"}, headers={"x-extra": "e"}
    )

    assert seen["url"].endswith("/ep?p=1")
    assert seen["vin"] == "V1"
    assert seen["extra"] == "e"


@pytest.mark.asyncio
async def test_request_raw_retries_transient_then_succeeds(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    statuses = iter([503, 429, 200])
    c = _with_client(lambda _r: httpx.Response(next(statuses), json={}))

    resp = await c.request_raw("GET", "/x")

    assert resp.status_code == 200
    assert sleeps == [2, 4]


@pytest.mark.asyncio
async def test_request_raw_gives_up_after_all_retries(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    calls = []

    def handler(_r):
        calls.append(1)
        return httpx.Response(500, text="boom")

    c = _with_client(handler)

    with pytest.raises(ToyotaApiError, match="500, boom"):
        await c.request_raw("GET", "/x")

    assert len(calls) == 4
    assert sleeps == [2, 4, 8]


@pytest.mark.asyncio
async def test_request_raw_no_retry_when_disabled(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    calls = []

    def handler(_r):
        calls.append(1)
        return httpx.Response(503)

    c = _with_client(handler)

    with pytest.raises(ToyotaApiError):
        await c.request_raw("GET", "/x", retry_transient=False)

    assert len(calls) == 1
    asyncio.sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_request_raw_client_error_fails_fast(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    calls = []

    def handler(_r):
        calls.append(1)
        return httpx.Response(404, text="missing")

    c = _with_client(handler)

    with pytest.raises(ToyotaApiError, match="404, missing"):
        await c.request_raw("GET", "/x")

    assert len(calls) == 1


# --- aclose -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_aclose_without_client_is_noop():
    c = _make()
    await c.aclose()
    assert c._client is None


@pytest.mark.asyncio
async def test_aclose_keeps_injected_client_open():
    client = httpx.AsyncClient()
    c = _make(http_client=client)

    await c.aclose()

    assert c._client is client
    assert not client.is_closed
    await client.aclose()


# --- _prepare_headers -------------------------------------------------------


def test_prepare_headers_toyota_defaults():
    c = _make()
    c._token_info = _valid_token_info()

    headers = c._prepare_headers()

    assert headers["authorization"] == "Bearer access"
    assert headers["x-guid"] == "uuid-1"
    assert headers["x-brand"] == "T"
    assert "x-appbrand" not in headers
    assert "vin" not in headers


@pytest.mark.parametrize("brand", ["L", "S"])
def test_prepare_headers_lexus_subaru_brand_headers(brand):
    c = _make(brand=brand)
    c._token_info = _valid_token_info()

    headers = c._prepare_headers(vin="V1", additional_headers={"x-brand": "override"})

    assert headers["x-appbrand"] == brand
    assert headers["brand"] == brand
    assert headers["vin"] == "V1"
    assert headers["x-brand"] == "override"


# --- request_json -----------------------------------------------------------


@pytest.mark.asyncio
async def test_request_json_with_retry_returns_json():
    c = _make()
    c.request_raw = AsyncMock(return_value=httpx.Response(200, json={"a": 1}))

    result = await c.request_json("GET", "/x", "V1", {"b": 1}, {"c": 2}, {"d": 3})

    assert result == {"a": 1}
    c.request_raw.assert_awaited_once_with(
        "GET", "/x", "V1", {"b": 1}, {"c": 2}, {"d": 3}
    )


@pytest.mark.asyncio
async def test_request_json_without_retry_passes_flag():
    c = _make()
    c.request_raw = AsyncMock(return_value=httpx.Response(200, json={"a": 1}))

    await c.request_json("POST", "/x", retry_transient=False)

    c.request_raw.assert_awaited_once_with(
        "POST", "/x", None, None, None, None, retry_transient=False
    )


@pytest.mark.asyncio
async def test_request_json_empty_body_returns_empty_dict():
    c = _make()
    c.request_raw = AsyncMock(return_value=httpx.Response(202))

    assert await c.request_json("POST", "/x") == {}
