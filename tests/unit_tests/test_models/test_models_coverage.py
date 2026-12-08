"""Coverage tests for trips, summary, service history, location, notification."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from pytoyoda.models.climate import ClimateSettings
from pytoyoda.models.endpoints.climate import ClimateSettingsResponseModel
from pytoyoda.models.endpoints.location import LocationResponseModel
from pytoyoda.models.endpoints.notifications import NotificationModel
from pytoyoda.models.endpoints.service_history import ServiceHistoryModel
from pytoyoda.models.endpoints.status import RemoteStatusModel
from pytoyoda.models.endpoints.trips import (
    _HDCModel,
    _SummaryBaseModel,
    _TripModel,
)
from pytoyoda.models.location import Location
from pytoyoda.models.lock_status import Doors, Windows, _tristate
from pytoyoda.models.nofication import Notification
from pytoyoda.models.service_history import ServiceHistory
from pytoyoda.models.summary import Summary
from pytoyoda.models.trips import Trip

# --- endpoints/trips.py ------------------------------------------------------


def test_summary_add_none_returns_copy() -> None:
    """Adding None returns an equal but distinct copy."""
    base = _SummaryBaseModel(length=5)
    result = base + None  # type: ignore[operator]
    assert result == base
    assert result is not base


def test_summary_add_countries_none_on_left_merges_unique() -> None:
    """Countries are created when missing and merged without duplicates."""
    left = _SummaryBaseModel(length=1)
    right = _SummaryBaseModel(length=2, countries=["DE", "FR"])
    result = left + right
    assert result.countries == ["DE", "FR"]
    assert result.length == 3
    merged = result + _SummaryBaseModel(countries=["FR", "AT"])
    assert merged.countries == ["DE", "FR", "AT"]
    assert left.countries is None


def test_summary_add_countries_other_empty_keeps_left() -> None:
    """No countries on the right leaves the left untouched."""
    left = _SummaryBaseModel(countries=["DE"])
    assert (left + _SummaryBaseModel()).countries == ["DE"]


def test_summary_add_max_and_average_speed() -> None:
    """Max speed is the maximum, average speed the mean when no durations exist."""
    result = _SummaryBaseModel(maxSpeed=100.0, averageSpeed=40.0) + (
        _SummaryBaseModel(maxSpeed=120.0, averageSpeed=60.0)
    )
    assert result.max_speed == 120.0
    assert result.average_speed == 50.0


def test_summary_add_average_speed_is_weighted_by_duration() -> None:
    """A longer period counts more towards the average speed."""
    result = _SummaryBaseModel(duration=3600, averageSpeed=100.0) + (
        _SummaryBaseModel(duration=1200, averageSpeed=20.0)
    )
    assert result.average_speed == 80.0
    assert result.duration == 4800


def test_summary_add_average_speed_weighting_is_associative() -> None:
    """Chaining additions gives the same average regardless of grouping."""
    a = _SummaryBaseModel(duration=3600, averageSpeed=100.0)
    b = _SummaryBaseModel(duration=1200, averageSpeed=20.0)
    c = _SummaryBaseModel(duration=600, averageSpeed=50.0)
    assert (a + b + c).average_speed == pytest.approx((a + (b + c)).average_speed)


def test_summary_add_speeds_left_none_takes_right() -> None:
    """A missing left speed is replaced by the right one."""
    result = _SummaryBaseModel() + _SummaryBaseModel(maxSpeed=80.0, averageSpeed=30.0)
    assert result.max_speed == 80.0
    assert result.average_speed == 30.0


def test_summary_add_speeds_right_none_keeps_left() -> None:
    """A missing right speed keeps the left one."""
    result = _SummaryBaseModel(maxSpeed=80.0, averageSpeed=30.0) + _SummaryBaseModel()
    assert result.max_speed == 80.0
    assert result.average_speed == 30.0


def test_hdc_add() -> None:
    """HDC models add field-wise and handle None."""
    left = _HDCModel(evTime=10, evDistance=100)
    result = left + _HDCModel(evTime=5, evDistance=None)
    assert result.ev_time == 15
    assert result.ev_distance == 100
    assert left.ev_time == 10
    same = left + None  # type: ignore[operator]
    assert same == left
    assert same is not left


# --- trips.py ----------------------------------------------------------------


def _trip_model(**kwargs: object) -> _TripModel:
    return _TripModel.model_validate(kwargs)


FULL_TRIP = {
    "summary": {
        "startLat": 1.5,
        "startLon": 2.5,
        "startTs": "2024-01-01T10:00:00Z",
        "endLat": 3.5,
        "endLon": 4.5,
        "endTs": "2024-01-01T11:00:00Z",
        "length": 10000,
        "duration": 3600,
        "fuelConsumption": 1000.0,
    },
    "scores": {
        "global": 90,
        "acceleration": 80,
        "braking": 70,
        "advice": 60,
        "constantSpeed": 50,
    },
    "hdc": {"evTime": 600, "evDistance": 2000},
    "route": [{"lat": 1.0, "lon": 2.0}, {"lat": 3.0, "lon": 4.0}],
}


def test_trip_full_metric() -> None:
    """All trip properties are derived from the trip model in metric mode."""
    trip = Trip(_trip_model(**FULL_TRIP), metric=True)
    assert trip.locations is not None
    assert (trip.locations.start.lat, trip.locations.start.lon) == (1.5, 2.5)
    assert (trip.locations.end.lat, trip.locations.end.lon) == (3.5, 4.5)
    assert trip.start_time == datetime(2024, 1, 1, 10, tzinfo=UTC)
    assert trip.end_time == datetime(2024, 1, 1, 11, tzinfo=UTC)
    assert trip.duration == timedelta(hours=1)
    assert trip.distance == pytest.approx(10.0)
    assert trip.ev_duration == timedelta(minutes=10)
    assert trip.ev_distance == pytest.approx(2.0)
    assert trip.fuel_consumed > 0
    assert trip.average_fuel_consumed == pytest.approx(10.0)
    assert trip.score == 90
    assert trip.score_acceleration == 80
    assert trip.score_braking == 70
    assert trip.score_advice == 60
    assert trip.score_constant_speed == 50
    assert trip.route is not None
    assert [(p.lat, p.lon) for p in trip.route] == [(1.0, 2.0), (3.0, 4.0)]


def test_trip_imperial_differs_from_metric() -> None:
    """Imperial mode converts distance, fuel and consumption."""
    metric = Trip(_trip_model(**FULL_TRIP), metric=True)
    imperial = Trip(_trip_model(**FULL_TRIP), metric=False)
    assert imperial.distance != metric.distance
    assert imperial.distance == pytest.approx(10.0 / 1.609344, rel=1e-2)
    assert imperial.ev_distance != metric.ev_distance
    assert imperial.fuel_consumed != metric.fuel_consumed
    assert imperial.average_fuel_consumed != metric.average_fuel_consumed


def test_trip_empty_returns_defaults() -> None:
    """A trip without any data yields None / zero defaults."""
    trip = Trip(_trip_model(), metric=True)
    assert trip.locations is None
    assert trip.start_time is None
    assert trip.end_time is None
    assert trip.duration is None
    assert trip.distance is None
    assert trip.ev_duration is None
    assert trip.ev_distance is None
    assert trip.fuel_consumed == 0.0
    assert trip.average_fuel_consumed == 0.0
    assert trip.score == 0
    assert trip.score_acceleration == 0
    assert trip.score_braking == 0
    assert trip.score_advice == 0
    assert trip.score_constant_speed == 0
    assert trip.route is None


def test_trip_zero_values_yield_none() -> None:
    """Zero-valued summary/hdc fields count as missing."""
    trip = Trip(
        _trip_model(
            summary={"length": 0, "duration": 0, "fuelConsumption": 5.0},
            hdc={"evTime": 0, "evDistance": 0},
            scores={"global": 0},
        ),
        metric=True,
    )
    assert trip.duration is None
    assert trip.distance is None
    assert trip.ev_duration is None
    assert trip.ev_distance is None
    # fuel but no length: no average possible
    assert trip.average_fuel_consumed == 0.0
    assert trip.score == 0


# --- summary.py --------------------------------------------------------------


def _summary(*, metric: bool = True, **kwargs: object) -> Summary:
    hdc = kwargs.pop("hdc", None)
    scores = kwargs.pop("scores", None)
    return Summary(
        _SummaryBaseModel.model_validate(kwargs),
        metric,
        date(2024, 1, 1),
        date(2024, 1, 7),
        hdc,  # type: ignore[arg-type]
        scores,  # type: ignore[arg-type]
    )


def test_summary_full_metric() -> None:
    """Summary exposes converted values in metric mode."""
    s = _summary(
        averageSpeed=50.0,
        countries=["DE"],
        duration=3600,
        length=20000,
        fuelConsumption=2000.0,
        hdc=_HDCModel(evTime=60, evDistance=1000),
        scores=[80, 90],
    )
    assert s.average_speed == 50.0
    assert s.countries == ["DE"]
    assert s.duration == timedelta(hours=1)
    assert s.distance == pytest.approx(20.0)
    assert s.ev_duration == timedelta(minutes=1)
    assert s.ev_distance == pytest.approx(1.0)
    assert s.from_date == date(2024, 1, 1)
    assert s.to_date == date(2024, 1, 7)
    assert s.fuel_consumed > 0
    assert s.hybrid_score == 85
    assert s.average_fuel_consumed == pytest.approx(10.0)


def test_summary_imperial_differs() -> None:
    """Imperial summary converts distance, fuel and consumption."""
    kwargs = {"averageSpeed": 50.0, "length": 20000, "fuelConsumption": 2000.0}
    metric = _summary(metric=True, **kwargs)
    imperial = _summary(metric=False, **kwargs)
    assert imperial.average_speed != metric.average_speed
    assert imperial.distance != metric.distance
    assert imperial.fuel_consumed != metric.fuel_consumed
    assert imperial.average_fuel_consumed != metric.average_fuel_consumed


def test_summary_empty_defaults() -> None:
    """Summary without data yields None / zero defaults."""
    s = _summary()
    assert s.average_speed is None
    assert s.countries is None
    assert s.duration is None
    assert s.distance is None
    assert s.ev_duration is None
    assert s.ev_distance is None
    assert s.fuel_consumed == 0.0
    assert s.hybrid_score is None
    assert s.average_fuel_consumed == 0.0


# --- service_history.py ------------------------------------------------------


def test_service_history_populated_metric() -> None:
    """Service history exposes record fields."""
    model = ServiceHistoryModel.model_validate(
        {
            "customerCreatedRecord": True,
            "mileage": 1000,
            "unit": "km",
            "notes": "n",
            "operationsPerformed": ["oil"],
            "roNumber": "42",
            "serviceCategory": "cat",
            "serviceDate": "2024-02-03",
            "serviceProvider": "prov",
            "servicingDealer": {"name": "dealer"},
        }
    )
    sh = ServiceHistory(model)
    assert sh.service_date == date(2024, 2, 3)
    assert sh.customer_created_record is True
    assert sh.odometer == pytest.approx(1000)
    assert sh.notes == "n"
    assert sh.operations_performed == ["oil"]
    assert sh.ro_number == "42"
    assert sh.service_category == "cat"
    assert sh.service_provider == "prov"
    assert sh.servicing_dealer == {"name": "dealer"}
    imperial = ServiceHistory(model, metric=False)
    assert imperial.odometer == pytest.approx(1000 / 1.609344, rel=1e-2)


def test_service_history_none() -> None:
    """Without a record every property is None."""
    sh = ServiceHistory()
    assert sh.service_date is None
    assert sh.customer_created_record is None
    assert sh.odometer is None
    assert sh.notes is None
    assert sh.operations_performed is None
    assert sh.ro_number is None
    assert sh.service_category is None
    assert sh.service_provider is None
    assert sh.servicing_dealer is None


@pytest.mark.parametrize(
    "extra",
    [{"mileage": 5}, {"unit": "km"}],
    ids=["no-unit", "no-mileage"],
)
def test_service_history_odometer_incomplete(extra: dict) -> None:
    """Odometer needs both mileage and unit."""
    model = ServiceHistoryModel.model_validate(
        {"notes": None, "operationsPerformed": None, "roNumber": None, **extra}
    )
    assert ServiceHistory(model).odometer is None


# --- location.py -------------------------------------------------------------


def test_location_populated() -> None:
    """Location exposes values from the payload."""
    resp = LocationResponseModel.model_validate(
        {
            "payload": {
                "vehicleLocation": {
                    "displayName": "Somewhere",
                    "latitude": 1.25,
                    "longitude": 2.5,
                    "locationAcquisitionDatetime": "2024-01-01T10:00:00Z",
                }
            }
        }
    )
    loc = Location(resp)
    assert loc.latitude == 1.25
    assert loc.longitude == 2.5
    assert loc.timestamp == datetime(2024, 1, 1, 10, tzinfo=UTC)
    assert loc.state == "Somewhere"


@pytest.mark.parametrize(
    "resp",
    [LocationResponseModel(), LocationResponseModel(payload={})],
    ids=["no-payload", "empty-payload"],
)
def test_location_missing(resp: LocationResponseModel) -> None:
    """Without a vehicle location all values are None."""
    loc = Location(resp)
    assert loc.latitude is None
    assert loc.longitude is None
    assert loc.timestamp is None
    assert loc.state is None


def test_location_without_data() -> None:
    """A None response is tolerated."""
    loc = Location(None)  # type: ignore[arg-type]
    assert loc.latitude is None


# --- nofication.py -----------------------------------------------------------


def test_notification_properties() -> None:
    """Notification maps the endpoint fields."""
    model = NotificationModel.model_validate(
        {
            "category": "ChargingAlert",
            "readTimestamp": "2024-01-01T10:00:00Z",
            "message": "hello",
            "type": "Alert",
            "notificationDate": "2024-01-01T09:00:00Z",
        }
    )
    n = Notification(model)
    assert n.category == "ChargingAlert"
    assert n.read == datetime(2024, 1, 1, 10, tzinfo=UTC)
    assert n.message == "hello"
    assert n.type == "Alert"
    assert n.date == datetime(2024, 1, 1, 9, tzinfo=UTC)


# --- climate.py / lock_status.py gaps ---------------------------------------


def test_climate_duration_none_without_settings() -> None:
    """No payload means no duration; a payload with duration maps to minutes."""
    assert ClimateSettings(ClimateSettingsResponseModel()).duration is None
    with_duration = ClimateSettingsResponseModel.model_validate(
        {"payload": {"duration": 10}}
    )
    assert ClimateSettings(with_duration).duration == timedelta(minutes=10)
    without = ClimateSettingsResponseModel.model_validate({"payload": {}})
    assert ClimateSettings(without).duration is None


def test_tristate_non_string_is_none() -> None:
    """Non-string values never map to a bool."""
    assert _tristate(1, frozenset({"a"}), frozenset({"b"})) is None  # type: ignore[arg-type]


def test_rear_doors_and_windows_without_data() -> None:
    """Rear door/window lookups tolerate missing doors/windows."""
    status = RemoteStatusModel.model_validate({})
    doors = Doors(status)
    assert doors.driver_rear_seat.closed is None
    assert doors.passenger_rear_seat.closed is None
    windows = Windows(status)
    assert windows.driver_rear_seat.closed is None
    assert windows.passenger_rear_seat.closed is None
