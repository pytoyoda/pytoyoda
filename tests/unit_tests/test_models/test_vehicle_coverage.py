"""Coverage tests for pytoyoda.models.vehicle.Vehicle and VehicleType."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from pytoyoda.exceptions import ToyotaApiError
from pytoyoda.models.endpoints.notifications import NotificationModel
from pytoyoda.models.endpoints.service_history import ServiceHistoryModel
from pytoyoda.models.endpoints.trips import (
    _HistogramModel,
    _SummaryItemModel,
    _TripModel,
)
from pytoyoda.models.endpoints.vehicle_guid import VehicleGuidModel
from pytoyoda.models.summary import SummaryType
from pytoyoda.models.vehicle import EndpointDefinition, Vehicle, VehicleType

VIN = "TESTVIN0000000001"
TODAY = date.today()  # noqa: DTZ011


def _guid(**overrides: Any) -> VehicleGuidModel:
    payload: dict[str, Any] = {
        "alerts": [],
        "brand": "T",
        "capabilities": [],
        "evVehicle": False,
        "extendedCapabilities": {},
        "features": {},
        "fuelType": "P",
        "nickName": "Test Toyota",
        "services": [],
        "subscriptions": [],
        "vin": VIN,
    }
    payload.update(overrides)
    return VehicleGuidModel(**payload)


def _api() -> MagicMock:
    api = MagicMock()
    for name in (
        "get_trips",
        "get_trip_details",
        "refresh_electric_realtime_status",
        "refresh_vehicle_status",
        "refresh_climate_status",
        "send_climate_control_command",
        "send_command",
        "send_next_charging_command",
        "create_charging_schedule",
        "update_charging_schedule",
        "delete_charging_schedule",
    ):
        setattr(api, name, AsyncMock(return_value=f"{name}-result"))
    return api


def _vehicle(api: MagicMock | None = None, **guid_overrides: Any) -> Vehicle:
    return Vehicle(api or _api(), _guid(**guid_overrides))


def _endpoint_names(vehicle: Vehicle) -> set[str]:
    return {e.name for e in vehicle._endpoint_collect}


# ---------------------------------------------------------------- VehicleType


@pytest.mark.parametrize(
    ("fuel_type", "expected"),
    [
        ("B", VehicleType.FULL_HYBRID),
        ("E", VehicleType.ELECTRIC),
        ("I", VehicleType.PLUG_IN_HYBRID),
        ("P", VehicleType.FUEL_ONLY),
        (None, VehicleType.FUEL_ONLY),
    ],
)
def test_vehicle_type_from_fuel_type(fuel_type, expected) -> None:
    assert (
        VehicleType.from_vehicle_info(SimpleNamespace(fuel_type=fuel_type)) is expected
    )


def test_vehicle_type_without_fuel_type_attribute() -> None:
    class Broken:
        @property
        def fuel_type(self) -> str:
            raise AttributeError

    assert VehicleType.from_vehicle_info(Broken()) is VehicleType.FUEL_ONLY


# ---------------------------------------------------------------- construction


def test_missing_vin_raises() -> None:
    with pytest.raises(ToyotaApiError, match="could not be determined"):
        Vehicle(_api(), SimpleNamespace(vin=None))


def test_endpoint_capability_from_location_flags() -> None:
    plain = _vehicle()
    assert "location" not in _endpoint_names(plain)
    assert {"health_status", "notifications", "trip_history"} <= _endpoint_names(plain)

    via_ext = _vehicle(extendedCapabilities={"lastParkedCapable": True})
    assert "location" in _endpoint_names(via_ext)


def test_vehicle_basic_properties() -> None:
    vehicle = _vehicle(fuelType="E")
    assert vehicle.vin == VIN
    assert vehicle.alias == "Test Toyota"
    assert vehicle.type == "electric"
    assert "electric_status" in _endpoint_names(vehicle)


# ---------------------------------------------------------------- update()


def _ep(name: str, calls: list[str]) -> EndpointDefinition:
    async def fn() -> str:
        calls.append(name)
        return f"data-{name}"

    return EndpointDefinition(name=name, capable=True, function=fn)


@pytest.mark.asyncio
async def test_update_skip_and_only() -> None:
    vehicle = _vehicle()
    calls: list[str] = []
    vehicle._endpoint_collect = [_ep("a", calls), _ep("b", calls), _ep("c", calls)]

    with pytest.raises(ValueError, match="either skip or only"):
        await vehicle.update(skip=["a"], only=["b"])
    assert calls == []

    await vehicle.update(skip=["b"])
    assert calls == ["a", "c"]

    calls.clear()
    await vehicle.update(only=["b"])
    assert calls == ["b"]
    assert vehicle._endpoint_data["b"] == "data-b"


# ---------------------------------------------------------------- getters


def test_getters_without_endpoint_data() -> None:
    vehicle = _vehicle()
    assert vehicle.notifications is None
    assert vehicle.service_history is None
    assert vehicle.get_latest_service_history() is None
    assert vehicle.last_trip is None
    assert vehicle.trip_history is None
    assert vehicle.dashboard is not None
    assert vehicle.dashboard.odometer is None
    assert vehicle.climate_settings is not None
    assert vehicle.climate_status is not None
    assert vehicle.electric_status is not None
    assert vehicle.electric_status.battery_level is None
    assert vehicle.location is not None
    assert vehicle.lock_status is not None


def test_notifications_flattened() -> None:
    vehicle = _vehicle()
    n1 = NotificationModel(category="ChargingAlert", messageId="1")
    n2 = NotificationModel(category="RemoteCommand", messageId="2")
    n3 = NotificationModel(category="Other", messageId="3")
    vehicle._endpoint_data["notifications"] = SimpleNamespace(
        payload=[
            SimpleNamespace(notifications=[n1, n2]),
            SimpleNamespace(notifications=[n3]),
        ]
    )
    result = vehicle.notifications
    assert result is not None
    assert [n.category for n in result] == ["ChargingAlert", "RemoteCommand", "Other"]


def _history(day: date, category: str) -> ServiceHistoryModel:
    return ServiceHistoryModel(
        serviceDate=day.isoformat(),
        serviceCategory=category,
        notes=None,
        operationsPerformed=None,
        roNumber=None,
    )


def test_service_history_and_latest() -> None:
    vehicle = _vehicle()
    payload = SimpleNamespace(
        service_histories=[
            _history(date(2024, 1, 1), "A"),
            _history(date(2025, 6, 1), "B"),
            _history(date(2025, 6, 1), "C"),
        ]
    )
    vehicle._endpoint_data["service_history"] = SimpleNamespace(payload=payload)
    result = vehicle.service_history
    assert result is not None
    assert len(result) == 3
    latest = vehicle.get_latest_service_history()
    assert latest is not None
    assert (latest.service_date, latest.service_category) == (date(2025, 6, 1), "C")


def test_service_history_with_empty_payload() -> None:
    vehicle = _vehicle()
    vehicle._endpoint_data["service_history"] = SimpleNamespace(payload=None)
    assert vehicle.service_history is None
    assert vehicle.get_latest_service_history() is None


def _trip(index: int) -> _TripModel:
    return _TripModel(
        id=str(uuid.UUID(int=index)),
        category=0,
        summary={"length": 1000 * index, "duration": 60},
    )


def test_last_trip_and_trip_history() -> None:
    vehicle = _vehicle()
    vehicle._endpoint_data["trip_history"] = SimpleNamespace(
        payload=SimpleNamespace(trips=[_trip(1), _trip(2)])
    )
    assert vehicle.last_trip is not None
    assert vehicle.last_trip.distance == 1.0
    history = vehicle.trip_history
    assert history is not None
    assert [t.distance for t in history] == [1.0, 2.0]


def test_last_trip_with_empty_trip_list() -> None:
    vehicle = _vehicle()
    vehicle._endpoint_data["trip_history"] = SimpleNamespace(
        payload=SimpleNamespace(trips=[])
    )
    assert vehicle.last_trip is None
    assert vehicle.trip_history == []


# ---------------------------------------------------------------- delegation


@pytest.mark.asyncio
async def test_commands_delegate_to_api() -> None:
    api = _api()
    vehicle = _vehicle(api)
    request, schedule, command = MagicMock(), MagicMock(), MagicMock()

    assert (
        await vehicle.refresh_electric_realtime_status()
        == "refresh_electric_realtime_status-result"
    )
    api.refresh_electric_realtime_status.assert_awaited_once_with(VIN)

    assert await vehicle.refresh_status() == "refresh_vehicle_status-result"
    api.refresh_vehicle_status.assert_awaited_once_with(VIN)

    assert await vehicle.refresh_climate_status() == "refresh_climate_status-result"
    api.refresh_climate_status.assert_awaited_once_with(VIN)

    assert await vehicle.set_climate(request) == "send_climate_control_command-result"
    api.send_climate_control_command.assert_awaited_once_with(VIN, request)

    assert await vehicle.post_command("cmd", beeps=2) == "send_command-result"
    api.send_command.assert_awaited_once_with(VIN, command="cmd", beeps=2)

    assert (
        await vehicle.send_next_charging_command(command)
        == "send_next_charging_command-result"
    )
    api.send_next_charging_command.assert_awaited_once_with(VIN, command=command)

    assert (
        await vehicle.create_charging_schedule(schedule)
        == "create_charging_schedule-result"
    )
    api.create_charging_schedule.assert_awaited_once_with(VIN, schedule)

    assert (
        await vehicle.update_charging_schedule(7, schedule)
        == "update_charging_schedule-result"
    )
    api.update_charging_schedule.assert_awaited_once_with(VIN, 7, schedule)

    assert (
        await vehicle.delete_charging_schedule(7) == "delete_charging_schedule-result"
    )
    api.delete_charging_schedule.assert_awaited_once_with(VIN, 7)


@pytest.mark.asyncio
async def test_set_alias_returns_value() -> None:
    vehicle = _vehicle()
    assert await vehicle.set_alias(True) is True
    assert await vehicle.set_alias(False) is False


def test_dump_all_includes_endpoint_data() -> None:
    vehicle = _vehicle()
    vehicle._endpoint_data["trip_history"] = _trip(1)
    dump = vehicle._dump_all()
    assert set(dump) == {"vehicle_info", "trip_history"}
    assert dump["trip_history"]["summary"]["length"] == 1000


# ---------------------------------------------------------------- get_summary


def _histogram(
    year: int,
    month: int,
    day: int,
    *,
    summary: bool = True,
    score: int | None = None,
    hdc: int | None = None,
) -> _HistogramModel:
    return _HistogramModel(
        year=year,
        month=month,
        day=day,
        summary={"length": 1000, "duration": 60} if summary else None,
        scores={"global": score} if score is not None else None,
        hdc={"evTime": hdc, "evDistance": hdc} if hdc is not None else None,
    )


def _item(
    year: int,
    month: int,
    histograms: list[_HistogramModel],
    *,
    summary: bool = True,
    score: int | None = None,
    hdc: int | None = None,
) -> _SummaryItemModel:
    return _SummaryItemModel(
        year=year,
        month=month,
        summary={"length": 1000 * len(histograms), "duration": 60} if summary else None,
        scores={"global": score} if score is not None else None,
        hdc={"evTime": hdc, "evDistance": hdc} if hdc is not None else None,
        histograms=histograms,
    )


def _summary_vehicle(items: list[_SummaryItemModel] | None) -> Vehicle:
    api = _api()
    payload = None if items is None else SimpleNamespace(summary=items)
    api.get_trips = AsyncMock(return_value=SimpleNamespace(payload=payload))
    return _vehicle(api)


@pytest.mark.asyncio
async def test_get_summary_argument_validation() -> None:
    vehicle = _summary_vehicle([])
    with pytest.raises(ValueError, match="limit must be >= 1"):
        await vehicle.get_summary(TODAY, TODAY, limit=0)
    with pytest.raises(ValueError, match="offset must be >= 0"):
        await vehicle.get_summary(TODAY, TODAY, offset=-1)


@pytest.mark.asyncio
async def test_get_summary_without_payload_or_data() -> None:
    assert await _summary_vehicle(None).get_summary(TODAY, TODAY) == []
    assert await _summary_vehicle([]).get_summary(TODAY, TODAY) == []


@pytest.mark.asyncio
async def test_get_summary_unknown_type() -> None:
    vehicle = _summary_vehicle([_item(2025, 1, [_histogram(2025, 1, 1)])])
    with pytest.raises(AssertionError, match="No such SummaryType"):
        await vehicle.get_summary(date(2025, 1, 1), date(2025, 1, 31), 99)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_get_summary_clamps_to_date_to_today() -> None:
    vehicle = _summary_vehicle([_item(2025, 1, [_histogram(2025, 1, 1)])])
    far_future = TODAY + timedelta(days=400)
    await vehicle.get_summary(date(2025, 1, 1), far_future, SummaryType.MONTHLY)
    assert vehicle._api.get_trips.await_args.args[2] == TODAY


@pytest.mark.asyncio
async def test_daily_summaries_skip_missing_summary_and_use_scores() -> None:
    vehicle = _summary_vehicle(
        [
            _item(
                2025,
                1,
                [
                    _histogram(2025, 1, 2, score=70),
                    _histogram(2025, 1, 1, summary=False),
                    _histogram(2025, 1, 3),
                ],
            )
        ]
    )
    result = await vehicle.get_summary(
        date(2025, 1, 1), date(2025, 1, 31), SummaryType.DAILY
    )
    assert [s.from_date for s in result] == [date(2025, 1, 2), date(2025, 1, 3)]
    assert result[0].hybrid_score == 70
    assert result[1].hybrid_score is None


@pytest.mark.asyncio
async def test_daily_summary_limit_and_offset() -> None:
    items = [_item(2025, 1, [_histogram(2025, 1, d) for d in (1, 2, 3, 4)])]
    vehicle = _summary_vehicle(items)
    result = await vehicle.get_summary(
        date(2025, 1, 1), date(2025, 1, 31), SummaryType.DAILY, limit=2, offset=1
    )
    assert [s.from_date for s in result] == [date(2025, 1, 2), date(2025, 1, 3)]


@pytest.mark.asyncio
async def test_weekly_summaries_accumulate_and_skip_empty_weeks() -> None:
    # 2025-01-06 is a Monday. Week 1: Mon (no summary) + Tue + Wed; week 2 empty.
    items = [
        _item(
            2025,
            1,
            [
                _histogram(2025, 1, 6, summary=False, score=60, hdc=5),
                _histogram(2025, 1, 7, score=80, hdc=5),
                _histogram(2025, 1, 8),
                _histogram(2025, 1, 13, summary=False),
                _histogram(2025, 1, 14, summary=False),
            ],
        )
    ]
    vehicle = _summary_vehicle(items)
    result = await vehicle.get_summary(
        date(2025, 1, 1), date(2025, 1, 31), SummaryType.WEEKLY
    )
    assert len(result) == 1
    week = result[0]
    assert (week.from_date, week.to_date) == (date(2025, 1, 6), date(2025, 1, 8))
    assert week.distance == 2.0  # two days with 1000 m each
    assert week.hybrid_score == 70


@pytest.mark.asyncio
async def test_weekly_summary_seed_summary_present() -> None:
    items = [
        _item(
            2025,
            1,
            [
                _histogram(2025, 1, 6),
                _histogram(2025, 1, 7, summary=False),
                _histogram(2025, 1, 8),
            ],
        )
    ]
    result = await _summary_vehicle(items).get_summary(
        date(2025, 1, 1), date(2025, 1, 31), SummaryType.WEEKLY
    )
    assert len(result) == 1
    assert result[0].distance == 2.0


@pytest.mark.asyncio
async def test_monthly_summaries() -> None:
    items = [
        _item(2025, 2, [_histogram(2025, 2, 1)], score=88),
        _item(2025, 1, [_histogram(2025, 1, 1)], summary=False),
        _item(2025, 3, [_histogram(2025, 3, 1)]),
    ]
    result = await _summary_vehicle(items).get_summary(
        date(2025, 2, 10), date(2025, 3, 15), SummaryType.MONTHLY
    )
    assert len(result) == 2
    assert (result[0].from_date, result[0].to_date) == (
        date(2025, 2, 10),
        date(2025, 2, 28),
    )
    assert result[0].hybrid_score == 88
    assert (result[1].from_date, result[1].to_date) == (
        date(2025, 3, 1),
        date(2025, 3, 15),
    )
    assert result[1].hybrid_score is None


@pytest.mark.asyncio
async def test_yearly_summary_single_month() -> None:
    items = [_item(2025, 3, [_histogram(2025, 3, 1)], score=50)]
    result = await _summary_vehicle(items).get_summary(
        date(2025, 1, 1), date(2025, 6, 30), SummaryType.YEARLY
    )
    assert len(result) == 1
    assert (result[0].from_date, result[0].to_date) == (
        date(2025, 3, 1),
        date(2025, 6, 30),
    )
    assert result[0].hybrid_score == 50


@pytest.mark.asyncio
async def test_yearly_summary_single_month_without_summary() -> None:
    items = [_item(2025, 3, [_histogram(2025, 3, 1)], summary=False)]
    result = await _summary_vehicle(items).get_summary(
        date(2025, 1, 1), date(2025, 6, 30), SummaryType.YEARLY
    )
    assert result == []


@pytest.mark.asyncio
async def test_yearly_summary_multiple_years() -> None:
    items = [
        _item(2024, 11, [_histogram(2024, 11, 1)], score=40, hdc=1),
        _item(2024, 12, [_histogram(2024, 12, 1)], score=60, hdc=1),
        _item(2025, 1, [_histogram(2025, 1, 1)], summary=False),
        _item(2025, 2, [_histogram(2025, 2, 1)], score=90),
        _item(2026, 1, [_histogram(2026, 1, 1)], summary=False),
        _item(2026, 2, [_histogram(2026, 2, 1)], summary=False),
    ]
    to_date = TODAY
    result = await _summary_vehicle(items).get_summary(
        date(2024, 1, 1), to_date, SummaryType.YEARLY
    )
    # 2026 has no usable month at all and is skipped
    assert len(result) == 2
    y2024, y2025 = result
    assert (y2024.from_date, y2024.to_date) == (date(2024, 11, 1), date(2024, 12, 31))
    assert y2024.distance == 2.0
    assert y2024.hybrid_score == 50
    assert (y2025.from_date, y2025.to_date) == (date(2025, 1, 1), date(2025, 12, 31))
    assert y2025.distance == 1.0
    assert y2025.hybrid_score == 90


@pytest.mark.asyncio
async def test_yearly_summary_seed_without_summary_is_filled_later() -> None:
    items = [
        _item(2025, 1, [_histogram(2025, 1, 1)], summary=False),
        _item(2025, 2, [_histogram(2025, 2, 1)]),
    ]
    result = await _summary_vehicle(items).get_summary(
        date(2025, 1, 1), TODAY, SummaryType.YEARLY
    )
    assert len(result) == 1
    assert result[0].distance == 1.0


@pytest.mark.parametrize(
    ("method", "summary_type"),
    [
        ("get_current_day_summary", SummaryType.DAILY),
        ("get_current_week_summary", SummaryType.WEEKLY),
        ("get_current_month_summary", SummaryType.MONTHLY),
        ("get_current_year_summary", SummaryType.YEARLY),
    ],
)
@pytest.mark.asyncio
async def test_current_period_summaries(
    monkeypatch: pytest.MonkeyPatch, method: str, summary_type: SummaryType
) -> None:
    vehicle = _summary_vehicle([])
    sentinel = [MagicMock(name="first"), MagicMock(name="second")]
    mock = AsyncMock(return_value=sentinel)
    monkeypatch.setattr(Vehicle, "get_summary", mock)
    assert await getattr(vehicle, method)() is sentinel[0]
    assert mock.await_args.kwargs["summary_type"] == summary_type

    mock.return_value = [sentinel[0]]
    assert await getattr(vehicle, method)() is sentinel[0]

    mock.return_value = []
    assert await getattr(vehicle, method)() is None


# ---------------------------------------------------------------- trips


def _trips_response(trips: list[_TripModel] | None, next_offset: int | None = None):
    pagination = SimpleNamespace(next_offset=next_offset)
    payload = SimpleNamespace(
        trips=trips, metadata=SimpleNamespace(pagination=pagination)
    )
    return SimpleNamespace(payload=payload)


@pytest.mark.asyncio
async def test_get_trips_argument_validation() -> None:
    vehicle = _vehicle()
    with pytest.raises(ValueError, match="limit must be >= 1"):
        await vehicle.get_trips(TODAY, TODAY, limit=0)
    with pytest.raises(ValueError, match="offset must be >= 0"):
        await vehicle.get_trips(TODAY, TODAY, offset=-2)


@pytest.mark.asyncio
async def test_get_trips_no_payload_and_none_trip_list() -> None:
    api = _api()
    api.get_trips = AsyncMock(return_value=SimpleNamespace(payload=None))
    assert await _vehicle(api).get_trips(TODAY, TODAY) == []

    api.get_trips = AsyncMock(return_value=_trips_response(None))
    assert await _vehicle(api).get_trips(TODAY, TODAY) == []


@pytest.mark.asyncio
async def test_get_trips_paginates_until_no_next_offset() -> None:
    api = _api()
    api.get_trips = AsyncMock(
        side_effect=[
            _trips_response([_trip(1), _trip(2)], next_offset=5),
            _trips_response([_trip(3)], next_offset=None),
        ]
    )
    trips = await _vehicle(api).get_trips(TODAY, TODAY)
    assert [t.distance for t in trips] == [1.0, 2.0, 3.0]
    assert api.get_trips.await_args_list[1].kwargs["offset"] == 5


@pytest.mark.asyncio
async def test_get_trips_with_full_route_loads_routes() -> None:
    api = _api()
    trip = _trip(1)
    api.get_trips = AsyncMock(return_value=_trips_response([trip]))
    route = [{"lat": 1.0, "lon": 2.0}]
    api.get_trip_details = AsyncMock(
        return_value=SimpleNamespace(payload=SimpleNamespace(route=route))
    )
    trips = await _vehicle(api).get_trips(TODAY, TODAY, full_route=True)
    assert len(trips) == 1
    api.get_trip_details.assert_awaited_once_with(VIN, trip.id)
    assert trip.route == route


@pytest.mark.asyncio
async def test_get_last_trip() -> None:
    api = _api()
    api.get_trips = AsyncMock(return_value=_trips_response([_trip(4)]))
    last = await _vehicle(api).get_last_trip()
    assert last is not None
    assert last.distance == 4.0

    api.get_trips = AsyncMock(return_value=_trips_response([]))
    assert await _vehicle(api).get_last_trip() is None


@pytest.mark.asyncio
async def test_get_recent_trips_validation_and_defaults() -> None:
    api = _api()
    api.get_trips = AsyncMock(return_value=_trips_response([_trip(1)]))
    vehicle = _vehicle(api)
    for bad in (0, 51):
        with pytest.raises(ValueError, match="limit must be between 1 and 50"):
            await vehicle.get_recent_trips(limit=bad)
    with pytest.raises(ValueError, match="offset must be >= 0"):
        await vehicle.get_recent_trips(offset=-1)

    trips = await vehicle.get_recent_trips()
    assert len(trips) == 1
    args = api.get_trips.await_args
    assert args.args[1] == TODAY - timedelta(days=90)
    assert args.args[2] == TODAY


@pytest.mark.asyncio
async def test_get_recent_trips_explicit_dates_empty_and_route() -> None:
    api = _api()
    vehicle = _vehicle(api)
    start, end = date(2025, 1, 1), date(2025, 1, 31)

    api.get_trips = AsyncMock(return_value=SimpleNamespace(payload=None))
    assert await vehicle.get_recent_trips(from_date=start, to_date=end) == []
    assert api.get_trips.await_args.args[1:3] == (start, end)

    api.get_trips = AsyncMock(return_value=_trips_response([]))
    assert await vehicle.get_recent_trips() == []

    trip = _trip(1)
    api.get_trips = AsyncMock(return_value=_trips_response([trip]))
    api.get_trip_details = AsyncMock(
        return_value=SimpleNamespace(payload=SimpleNamespace(route=[{"lat": 1.0}]))
    )
    result = await vehicle.get_recent_trips(with_route=True)
    assert len(result) == 1
    assert trip.route is not None


@pytest.mark.asyncio
async def test_load_routes_skips_trips_without_id_or_payload() -> None:
    api = _api()
    no_id = _TripModel(summary={"length": 1})
    no_payload = _trip(1)
    api.get_trip_details = AsyncMock(return_value=SimpleNamespace(payload=None))
    await _vehicle(api)._load_routes([no_id, no_payload])
    api.get_trip_details.assert_awaited_once_with(VIN, no_payload.id)
    assert no_id.route is None
    assert no_payload.route is None
