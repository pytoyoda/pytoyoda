"""Additional tests for pytoyoda.api: every endpoint wrapper and guard."""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from pytoyoda.api import Api
from pytoyoda.const import (
    VEHICLE_ASSOCIATION_ENDPOINT,
    VEHICLE_CLIMATE_CONTROL_ENDPOINT,
    VEHICLE_CLIMATE_SETTINGS_ENDPOINT,
    VEHICLE_CLIMATE_STATUS_ENDPOINT,
    VEHICLE_CLIMATE_STATUS_REFRESH_ENDPOINT,
    VEHICLE_COMMAND_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_ELECTRIC_CONTROL_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_ELECTRIC_REALTIME_STATUS_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_ELECTRIC_SCHEDULE_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_ELECTRIC_STATUS_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_REFRESH_STATUS_ENDPOINT,
    VEHICLE_GLOBAL_REMOTE_STATUS_ENDPOINT,
    VEHICLE_GUID_ENDPOINT,
    VEHICLE_HEALTH_STATUS_ENDPOINT,
    VEHICLE_LOCATION_ENDPOINT,
    VEHICLE_NOTIFICATION_HISTORY_ENDPOINT,
    VEHICLE_SERVICE_HISTORY_ENDPONT,
    VEHICLE_TELEMETRY_ENDPOINT,
    VEHICLE_TRIP_DETAIL_ENDPOINT,
    VEHICLE_TRIPS_ENDPOINT,
)
from pytoyoda.models.endpoints.climate import (
    ClimateSettingsResponseModel,
    ClimateStatusResponseModel,
    RemoteClimateControlResponseModel,
    V2RemoteClimateControlRequestModel,
)
from pytoyoda.models.endpoints.command import CommandType
from pytoyoda.models.endpoints.common import StatusModel
from pytoyoda.models.endpoints.electric import (
    ChargeCommandType,
    ChargeTime,
    ChargingScheduleRequest,
    Days,
    ElectricCommandResponseModel,
    ElectricResponseModel,
    NextChargeSettings,
)
from pytoyoda.models.endpoints.location import LocationResponseModel
from pytoyoda.models.endpoints.notifications import NotificationResponseModel
from pytoyoda.models.endpoints.refresh_status import RefreshStatusResponseModel
from pytoyoda.models.endpoints.service_history import ServiceHistoryResponseModel
from pytoyoda.models.endpoints.status import RemoteStatusResponseModel
from pytoyoda.models.endpoints.telemetry import TelemetryResponseModel
from pytoyoda.models.endpoints.trips import (
    TripDetailResponseModel,
    TripsResponseModel,
)
from pytoyoda.models.endpoints.vehicle_guid import VehiclesResponseModel
from pytoyoda.models.endpoints.vehicle_health import VehicleHealthResponseModel

VIN = "Random0815"


@pytest.fixture
def api():
    """Api with a mocked controller and a mocked parse helper."""
    instance = Api(controller=AsyncMock())
    instance._request_and_parse = AsyncMock(return_value="parsed")
    return instance


@pytest.mark.asyncio
async def test_set_vehicle_alias_sends_raw_put(api):
    api.controller.request_raw = AsyncMock(return_value="raw")

    result = await api.set_vehicle_alias(alias="MyCar", guid="guid-1", vin=VIN)

    assert result == "raw"
    kwargs = api.controller.request_raw.call_args.kwargs
    assert kwargs["method"] == "PUT"
    assert kwargs["endpoint"] == VEHICLE_ASSOCIATION_ENDPOINT
    assert kwargs["vin"] == VIN
    assert kwargs["body"] == {"guid": "guid-1", "vin": VIN, "nickName": "MyCar"}
    assert kwargs["headers"]["Content-Type"] == "application/json"


@pytest.mark.asyncio
async def test_create_standard_headers(api):
    headers = await api._create_standard_headers()
    other = await api._create_standard_headers()

    assert headers["Content-Type"] == "application/json"
    assert UUID(headers["x-correlationid"])
    assert headers["x-correlationid"] != other["x-correlationid"]
    now_ms = datetime.now(UTC).timestamp() * 1000
    assert abs(int(headers["datetime"]) - now_ms) < 60_000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method_name", "model", "http_method", "endpoint"),
    [
        ("get_location", LocationResponseModel, "GET", VEHICLE_LOCATION_ENDPOINT),
        (
            "get_vehicle_health_status",
            VehicleHealthResponseModel,
            "GET",
            VEHICLE_HEALTH_STATUS_ENDPOINT,
        ),
        (
            "get_remote_status",
            RemoteStatusResponseModel,
            "GET",
            VEHICLE_GLOBAL_REMOTE_STATUS_ENDPOINT,
        ),
        (
            "get_vehicle_electric_status",
            ElectricResponseModel,
            "GET",
            VEHICLE_GLOBAL_REMOTE_ELECTRIC_STATUS_ENDPOINT,
        ),
        ("get_telemetry", TelemetryResponseModel, "GET", VEHICLE_TELEMETRY_ENDPOINT),
        (
            "get_notifications",
            NotificationResponseModel,
            "GET",
            VEHICLE_NOTIFICATION_HISTORY_ENDPOINT,
        ),
        (
            "get_service_history",
            ServiceHistoryResponseModel,
            "GET",
            VEHICLE_SERVICE_HISTORY_ENDPONT,
        ),
        (
            "refresh_electric_realtime_status",
            StatusModel,
            "POST",
            VEHICLE_GLOBAL_REMOTE_ELECTRIC_REALTIME_STATUS_ENDPOINT,
        ),
        (
            "refresh_vehicle_status",
            RefreshStatusResponseModel,
            "POST",
            VEHICLE_GLOBAL_REMOTE_REFRESH_STATUS_ENDPOINT,
        ),
        (
            "get_climate_status",
            ClimateStatusResponseModel,
            "GET",
            VEHICLE_CLIMATE_STATUS_ENDPOINT,
        ),
        (
            "refresh_climate_status",
            StatusModel,
            "POST",
            VEHICLE_CLIMATE_STATUS_REFRESH_ENDPOINT,
        ),
        (
            "get_climate_settings",
            ClimateSettingsResponseModel,
            "GET",
            VEHICLE_CLIMATE_SETTINGS_ENDPOINT,
        ),
    ],
)
async def test_simple_vin_endpoints(api, method_name, model, http_method, endpoint):
    result = await getattr(api, method_name)(VIN)

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        model, http_method, endpoint, vin=VIN
    )


@pytest.mark.asyncio
async def test_send_climate_control_command(api):
    request = V2RemoteClimateControlRequestModel(command="stop")

    result = await api.send_climate_control_command(VIN, request)

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        RemoteClimateControlResponseModel,
        "POST",
        VEHICLE_CLIMATE_CONTROL_ENDPOINT,
        vin=VIN,
        body={"command": "stop"},
    )


@pytest.mark.asyncio
async def test_get_trips_formats_endpoint(api):
    result = await api.get_trips(
        VIN, date(2024, 1, 2), date(2024, 1, 31), summary=False, limit=7, offset=3
    )

    assert result == "parsed"
    endpoint = VEHICLE_TRIPS_ENDPOINT.format(
        from_date=date(2024, 1, 2),
        to_date=date(2024, 1, 31),
        summary=False,
        limit=7,
        offset=3,
    )
    api._request_and_parse.assert_awaited_once_with(
        TripsResponseModel, "GET", endpoint, vin=VIN
    )


@pytest.mark.asyncio
async def test_get_trip_details(api):
    trip_id = UUID("123e4567-e89b-12d3-a456-426614174000")

    result = await api.get_trip_details(VIN, trip_id)

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        TripDetailResponseModel,
        "GET",
        VEHICLE_TRIP_DETAIL_ENDPOINT.format(trip_id=trip_id),
        vin=VIN,
    )


@pytest.mark.asyncio
async def test_send_command_posts_command_body(api):
    result = await api.send_command(VIN, CommandType.DOOR_LOCK)

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        StatusModel,
        "POST",
        VEHICLE_COMMAND_ENDPOINT,
        vin=VIN,
        body={"command": "door-lock"},
    )


@pytest.mark.asyncio
async def test_send_command_includes_beep_count(api):
    await api.send_command(VIN, CommandType.SOUND_HORN, beeps=2)

    api._request_and_parse.assert_awaited_once_with(
        StatusModel,
        "POST",
        VEHICLE_COMMAND_ENDPOINT,
        vin=VIN,
        body={"command": "sound-horn", "beepCount": 2},
    )


@pytest.mark.asyncio
async def test_send_next_charging_command(api):
    command = NextChargeSettings(
        command=ChargeCommandType.CHARGE_NOW,
    )

    result = await api.send_next_charging_command(VIN, command)

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        ElectricCommandResponseModel,
        "POST",
        VEHICLE_GLOBAL_REMOTE_ELECTRIC_CONTROL_ENDPOINT,
        vin=VIN,
        body=command.model_dump(exclude_none=True, by_alias=True),
    )


@pytest.fixture
def schedule():
    return ChargingScheduleRequest(
        enabled=True,
        type="startOnly",
        start_time=ChargeTime(hour=7, minute=30),
        days=Days(mon=1),
    )


@pytest.mark.asyncio
async def test_schedule_endpoints_do_not_retry_transient(api, schedule):
    await api.create_charging_schedule(VIN, schedule)
    await api.update_charging_schedule(VIN, 4, schedule)
    await api.delete_charging_schedule(VIN, 4)

    create, update, delete = api._request_and_parse.await_args_list
    schedule_endpoint = f"{VEHICLE_GLOBAL_REMOTE_ELECTRIC_SCHEDULE_ENDPOINT}/4"
    assert create.args[1:] == (
        "POST",
        VEHICLE_GLOBAL_REMOTE_ELECTRIC_SCHEDULE_ENDPOINT,
    )
    assert update.args[1:] == ("PUT", schedule_endpoint)
    assert update.kwargs["body"]["id"] == 4
    assert delete.args[1:] == ("DELETE", schedule_endpoint)
    assert delete.kwargs["retry_transient"] is False
    assert create.kwargs["retry_transient"] is False
    assert update.kwargs["retry_transient"] is False


@pytest.mark.parametrize("bad_id", ["1", 1.5, None, True])
def test_schedule_endpoint_rejects_non_int(bad_id):
    with pytest.raises(TypeError, match="non-negative integer"):
        Api._charging_schedule_endpoint(bad_id)


def test_schedule_endpoint_rejects_negative():
    with pytest.raises(ValueError, match="non-negative integer"):
        Api._charging_schedule_endpoint(-1)


def test_schedule_endpoint_accepts_zero():
    assert Api._charging_schedule_endpoint(0).endswith("/0")


@pytest.mark.asyncio
async def test_get_vehicles(api):
    result = await api.get_vehicles()

    assert result == "parsed"
    api._request_and_parse.assert_awaited_once_with(
        VehiclesResponseModel, "GET", VEHICLE_GUID_ENDPOINT
    )
