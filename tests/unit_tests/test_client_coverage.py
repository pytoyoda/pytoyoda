"""Additional tests for pytoyoda.client.MyT (login, aclose, get_vehicles)."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from pytoyoda.client import MyT
from pytoyoda.exceptions import ToyotaLoginError
from pytoyoda.models.vehicle import Vehicle

USER = "user@example.com"


@pytest.fixture
def client() -> MyT:
    myt = MyT(USER, "dummy-password")
    myt._api = MagicMock()
    myt._api.controller = MagicMock()
    myt._api.controller.login = AsyncMock()
    myt._api.controller.aclose = AsyncMock()
    return myt


@pytest.mark.asyncio
async def test_login_delegates_to_controller(client):
    await client.login()
    client._api.controller.login.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_reraises_login_error(client):
    client._api.controller.login.side_effect = ToyotaLoginError("bad credentials")

    with pytest.raises(ToyotaLoginError, match="bad credentials"):
        await client.login()


@pytest.mark.asyncio
async def test_aclose_delegates_to_controller(client):
    await client.aclose()
    client._api.controller.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_vehicles_empty(client):
    client._api.get_vehicles = AsyncMock(return_value=MagicMock(payload=[]))

    assert await client.get_vehicles() == []


@pytest.mark.asyncio
async def test_get_vehicles_none_payload(client):
    client._api.get_vehicles = AsyncMock(return_value=MagicMock(payload=None))

    assert await client.get_vehicles() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("metric", [True, False])
async def test_get_vehicles_builds_vehicle_objects(client, monkeypatch, metric):
    created = []

    def fake_vehicle(api, data, metric):
        created.append((api, data, metric))
        return f"vehicle-{data}"

    monkeypatch.setattr("pytoyoda.client.Vehicle", fake_vehicle)
    client._use_metric = metric
    client._api.get_vehicles = AsyncMock(return_value=MagicMock(payload=["a", "b"]))

    vehicles = await client.get_vehicles()

    assert vehicles == ["vehicle-a", "vehicle-b"]
    assert created == [(client._api, "a", metric), (client._api, "b", metric)]
    assert Vehicle  # real class still importable
