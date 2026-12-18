"""Coverage tests for the electric endpoint models, ElectricStatus and Dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from pytoyoda.const import KILOMETERS_UNIT, MILES_UNIT
from pytoyoda.models.dashboard import Dashboard
from pytoyoda.models.electric_status import ElectricStatus
from pytoyoda.models.endpoints.electric import (
    ChargeTime,
    ChargingSchedule,
    ChargingScheduleRequest,
    Days,
    ElectricResponseModel,
    ElectricStatusModel,
    ScheduledChargeWindow,
)
from pytoyoda.models.endpoints.telemetry import TelemetryResponseModel
from pytoyoda.models.endpoints.vehicle_health import (
    VehicleHealthResponseModel,
)

REF = datetime(2025, 1, 6, 12, 0, tzinfo=UTC)  # a Monday


def _schedule(**overrides) -> ChargingSchedule:
    data = {
        "id": 1,
        "enabled": True,
        "type": "startEnd",
        "startTime": {"hour": 22, "minute": 0},
        "endTime": {"hour": 6, "minute": 0},
        "days": {"mon": 1},
    }
    data.update(overrides)
    return ChargingSchedule(**data)


def _electric_response(**payload) -> ElectricResponseModel:
    return ElectricResponseModel(
        status={"messages": [{"responseCode": "ok"}]}, payload=payload
    )


# ---------------------------------------------------------------- endpoints/electric


def test_next_charging_event_none_and_incomplete() -> None:
    assert ElectricStatusModel(nextChargingEvent=None).next_charging_event is None
    # weekDay missing
    model = ElectricStatusModel(nextChargingEvent={"startTime": {"hour": 1}})
    assert model.next_charging_event is None
    # neither start nor end time
    assert (
        ElectricStatusModel(nextChargingEvent={"weekDay": 2}).next_charging_event
        is None
    )


@pytest.mark.parametrize("key", ["startTime", "endTime"])
def test_next_charging_event_in_future(key: str) -> None:
    model = ElectricStatusModel(
        nextChargingEvent={
            "weekDay": 1,
            "type": "CHARGE",
            key: {"hour": 3, "minute": 15},
        }
    )
    event = model.next_charging_event
    assert event is not None
    assert event.event_type == "CHARGE"
    assert event.timestamp > datetime.now(UTC)
    assert event.timestamp - datetime.now(UTC) <= timedelta(days=7, minutes=1)
    assert (event.timestamp.hour, event.timestamp.minute) == (3, 15)
    assert event.timestamp.isoweekday() == 1


def test_next_charging_event_today_in_the_past_moves_to_next_week() -> None:
    now = datetime.now(UTC).astimezone()
    past = now - timedelta(hours=1)
    # Only meaningful if "one hour ago" is still today
    if past.date() != now.date():
        pytest.skip("too close to midnight")
    model = ElectricStatusModel(
        nextChargingEvent={
            "weekDay": now.isoweekday(),
            "type": "CHARGE",
            "startTime": {"hour": past.hour, "minute": past.minute},
        }
    )
    event = model.next_charging_event
    assert event is not None
    assert timedelta(days=6) < event.timestamp - now < timedelta(days=7)


def test_remaining_charge_time_serialized_as_timedelta() -> None:
    assert ElectricStatusModel(remainingChargeTime=90).model_dump()[
        "remaining_charge_time"
    ] == timedelta(minutes=90)
    assert ElectricStatusModel().model_dump()["remaining_charge_time"] is None


def test_schedule_requires_enabled_day() -> None:
    with pytest.raises(ValidationError, match="At least one day"):
        _schedule(days={"mon": 0})


def test_schedule_days_validator_rejects_none() -> None:
    validator = ChargingSchedule.__pydantic_decorators__.field_validators[
        "_validate_days"
    ].func
    with pytest.raises(ValueError, match="must be present"):
        validator(None)


def test_next_start_without_enabled_days_is_none() -> None:
    schedule = _schedule()
    schedule.days = Days()  # bypasses validation
    assert schedule._next_start(REF) is None
    assert schedule.next_occurrence(ref=REF) is None


def test_next_start_picks_earliest_candidate() -> None:
    schedule = _schedule(days={"mon": 1, "wed": 1})
    start = schedule._next_start(REF)
    # Monday 22:00 is still ahead of Monday 12:00
    assert start == datetime(2025, 1, 6, 22, 0, tzinfo=UTC)


def test_next_start_rolls_over_when_time_has_passed() -> None:
    schedule = _schedule(days={"mon": 1}, startTime={"hour": 8, "minute": 30})
    assert schedule._next_start(REF) == datetime(2025, 1, 13, 8, 30, tzinfo=UTC)


def test_end_and_duration() -> None:
    schedule = _schedule()
    start = datetime(2025, 1, 6, 22, 0, tzinfo=UTC)
    end, duration = schedule._end_and_duration(start)
    # end is before start on the clock, so it is on the next day
    assert end == datetime(2025, 1, 7, 6, 0, tzinfo=UTC)
    assert duration == timedelta(hours=8)

    same_day = _schedule(endTime={"hour": 23, "minute": 30})
    end, duration = same_day._end_and_duration(start)
    assert end == datetime(2025, 1, 6, 23, 30, tzinfo=UTC)
    assert duration == timedelta(hours=1, minutes=30)


def test_end_and_duration_without_end_time() -> None:
    schedule = _schedule(type="startOnly", endTime=None)
    assert schedule._end_and_duration(REF) == (None, None)


def test_next_occurrence_disabled() -> None:
    assert _schedule(enabled=False).next_occurrence(ref=REF) is None


def test_next_occurrence_with_explicit_ref() -> None:
    window = _schedule().next_occurrence(ref=REF)
    assert window == ScheduledChargeWindow(
        start=datetime(2025, 1, 6, 22, 0, tzinfo=UTC),
        end=datetime(2025, 1, 7, 6, 0, tzinfo=UTC),
        duration=timedelta(hours=8),
    )


def test_next_occurrence_defaults_ref_to_now() -> None:
    window = _schedule(
        days={"mon": 1, "tue": 1, "wed": 1, "thu": 1, "fri": 1, "sat": 1, "sun": 1}
    ).next_occurrence()
    assert window is not None
    assert window.start > datetime.now(UTC)
    assert window.start - datetime.now(UTC) <= timedelta(days=1, minutes=1)


def test_request_rejects_out_of_range_time() -> None:
    with pytest.raises(ValidationError, match="valid hour and minute"):
        ChargingScheduleRequest(
            enabled=True,
            type="startOnly",
            startTime=ChargeTime(hour=25, minute=0),
            days=Days(mon=1),
        )


def test_request_rejects_non_int_time_via_validator() -> None:
    validator = ChargingScheduleRequest.__pydantic_decorators__.field_validators[
        "validate_time"
    ].func
    bad = ChargeTime.model_construct(hour="1", minute=0)
    with pytest.raises(ValueError, match="valid hour and minute"):
        validator(bad)


def test_request_validate_time_allows_none() -> None:
    request = ChargingScheduleRequest(
        enabled=True,
        type="startOnly",
        startTime=ChargeTime(hour=1, minute=5),
        days=Days(sun=1),
    )
    assert request.end_time is None


def test_request_rejects_bad_days() -> None:
    with pytest.raises(ValidationError, match="only 0/1"):
        ChargingScheduleRequest(
            enabled=True,
            type="startOnly",
            startTime=ChargeTime(hour=1, minute=0),
            days=Days(mon=2),
        )
    with pytest.raises(ValidationError, match="at least one enabled"):
        ChargingScheduleRequest(
            enabled=True,
            type="startOnly",
            startTime=ChargeTime(hour=1, minute=0),
            days=Days(),
        )


def test_request_end_time_must_match_type() -> None:
    with pytest.raises(ValidationError, match="end time is required"):
        ChargingScheduleRequest(
            enabled=True,
            type="startEnd",
            startTime=ChargeTime(hour=1, minute=0),
            days=Days(mon=1),
        )
    with pytest.raises(ValidationError, match="end time is required"):
        ChargingScheduleRequest(
            enabled=True,
            type="startOnly",
            startTime=ChargeTime(hour=1, minute=0),
            endTime=ChargeTime(hour=2, minute=0),
            days=Days(mon=1),
        )


# ---------------------------------------------------------------- ElectricStatus


def _status(metric: bool = True, **payload) -> ElectricStatus:
    return ElectricStatus(_electric_response(**payload), metric=metric)


def _km(value: float) -> dict:
    return {"unit": "km", "value": value}


def test_electric_status_without_payload() -> None:
    status = ElectricStatus(None)
    assert status.battery_level is None
    assert status.phev_usable_battery_level is None
    assert status.charging_status is None
    assert status.remaining_charge_time is None
    assert status.ev_range is None
    assert status.ev_range_with_unit is None
    assert status.ev_range_with_ac is None
    assert status.ev_range_with_ac_with_unit is None
    assert status.can_set_next_charging_event is None
    assert status.last_update_timestamp is None
    assert status.next_charging_event is None
    assert status.charging_schedules is None
    assert status.has_active_charging_schedule is False
    assert status.active_scheduled_charging is None


def test_electric_status_passthrough_values() -> None:
    stamp = datetime(2025, 1, 1, 10, 0, tzinfo=UTC)
    status = _status(
        batteryLevel=55,
        phevUsableBatteryLevel=50,
        chargingStatus="charging",
        canSetNextChargingEvent=True,
        lastUpdateTimestamp=stamp.isoformat(),
        chargingSchedules=[
            {
                "id": 1,
                "enabled": True,
                "type": "startOnly",
                "startTime": {"hour": 1, "minute": 0},
                "days": {"tue": 1},
            }
        ],
    )
    assert status.battery_level == 55
    assert status.phev_usable_battery_level == 50
    assert status.charging_status == "charging"
    assert status.can_set_next_charging_event is True
    assert status.last_update_timestamp == stamp
    assert status.next_charging_event is None
    assert status.charging_schedules is not None
    assert len(status.charging_schedules) == 1


@pytest.mark.parametrize(
    ("value", "charging_status", "expected"),
    [
        (None, "charging", None),
        (30, "none", 30),
        (65535, "none", None),
        (65535, "charging", 65535),
        (1440, "none", 1440),
    ],
)
def test_remaining_charge_time(value, charging_status, expected) -> None:
    status = _status(remainingChargeTime=value, chargingStatus=charging_status)
    assert status.remaining_charge_time == expected


def test_ev_range_variants() -> None:
    assert _status(evRange=_km(100)).ev_range == 100
    wu = _status(evRange=_km(0)).ev_range_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (0, KILOMETERS_UNIT)
    assert _status().ev_range is None
    assert _status(evRange={"unit": "km"}).ev_range is None
    assert _status(evRange={"value": 3}).ev_range is None
    miles = _status(metric=False, evRange=_km(100)).ev_range_with_unit
    assert miles is not None
    assert miles.unit == MILES_UNIT
    assert miles.value == pytest.approx(62.14, abs=0.1)


def test_ev_range_with_ac_variants() -> None:
    assert _status(evRangeWithAc=_km(80)).ev_range_with_ac == 80
    wu = _status(evRangeWithAc=_km(80)).ev_range_with_ac_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (80, KILOMETERS_UNIT)
    assert _status().ev_range_with_ac is None
    assert _status(evRangeWithAc={"unit": "km"}).ev_range_with_ac is None
    assert _status(evRangeWithAc={"value": 1}).ev_range_with_ac is None


def _freeze_now(monkeypatch: pytest.MonkeyPatch, frozen: datetime) -> None:
    """Make ``datetime.now()`` in the electric status module return ``frozen``."""

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001, ANN206
            return frozen.astimezone(tz) if tz else frozen.replace(tzinfo=None)

    monkeypatch.setattr("pytoyoda.models.electric_status.datetime", _FrozenDatetime)


def test_active_scheduled_charging_picks_earliest_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Midnight, so both 03:00 and 05:00 are still ahead regardless of runner time.
    _freeze_now(monkeypatch, datetime(2025, 1, 6, 0, 0, tzinfo=UTC))

    def sched(i: int, enabled: bool, hour: int) -> dict:
        return {
            "id": i,
            "enabled": enabled,
            "type": "startOnly",
            "startTime": {"hour": hour, "minute": 0},
            "days": dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 1),
        }

    status = _status(
        chargingSchedules=[sched(1, False, 1), sched(2, True, 5), sched(3, True, 3)]
    )
    assert status.has_active_charging_schedule is True
    window = status.active_scheduled_charging
    assert window is not None
    assert window.start.hour == 3
    assert window.end is None


def test_active_scheduled_charging_only_disabled_or_empty() -> None:
    disabled = _status(
        chargingSchedules=[
            {
                "id": 1,
                "enabled": False,
                "type": "startOnly",
                "startTime": {"hour": 1, "minute": 0},
                "days": {"mon": 1},
            }
        ]
    )
    assert disabled.has_active_charging_schedule is False
    assert disabled.active_scheduled_charging is None
    assert _status(chargingSchedules=[]).active_scheduled_charging is None


def test_active_scheduled_charging_handles_unusable_and_failing_schedules(
    monkeypatch,
) -> None:
    status = _status(
        chargingSchedules=[
            {
                "id": 1,
                "enabled": True,
                "type": "startOnly",
                "startTime": {"hour": 1, "minute": 0},
                "days": {"mon": 1},
            },
            {
                "id": 2,
                "enabled": True,
                "type": "startOnly",
                "startTime": {"hour": 2, "minute": 0},
                "days": {"mon": 1},
            },
        ]
    )
    schedules = status.charging_schedules
    assert schedules is not None
    # first: disabled after has_active check passed; second: raises
    monkeypatch.setattr(
        ChargingSchedule,
        "next_occurrence",
        lambda self, ref=None: (_ for _ in ()).throw(ValueError("boom")),
    )
    assert status.active_scheduled_charging is None

    # a schedule that is disabled but sits next to an enabled one is skipped
    schedules[0].enabled = False
    monkeypatch.undo()
    window = status.active_scheduled_charging
    assert window is not None
    assert window.start.hour == 2


# ---------------------------------------------------------------- Dashboard


def _telemetry(**payload) -> TelemetryResponseModel:
    return TelemetryResponseModel(
        status={"messages": [{"responseCode": "ok"}]}, payload=payload
    )


def _health(**payload) -> VehicleHealthResponseModel:
    return VehicleHealthResponseModel(
        status={"messages": [{"responseCode": "ok"}]}, payload=payload
    )


def test_dashboard_empty() -> None:
    dash = Dashboard()
    assert dash.odometer is None
    assert dash.odometer_with_unit is None
    assert dash.fuel_level is None
    assert dash.battery_level is None
    assert dash.fuel_range is None
    assert dash.fuel_range_with_unit is None
    assert dash.battery_range is None
    assert dash.battery_range_with_unit is None
    assert dash.battery_range_with_ac is None
    assert dash.battery_range_with_ac_with_unit is None
    assert dash.range is None
    assert dash.range_with_unit is None
    assert dash.charging_status is None
    assert dash.remaining_charge_time is None
    assert dash.warning_lights is None
    assert dash.charging_schedules is None


def test_dashboard_odometer_and_levels() -> None:
    dash = Dashboard(
        telemetry=_telemetry(odometer={"unit": "km", "value": 1000}, fuelLevel=40),
        metric=True,
    )
    assert dash.odometer == 1000
    wu = dash.odometer_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (1000, KILOMETERS_UNIT)
    assert dash.fuel_level == 40

    miles = Dashboard(
        telemetry=_telemetry(odometer={"unit": "km", "value": 1000}), metric=False
    )
    assert miles.odometer == pytest.approx(621.4, abs=0.5)
    assert miles.odometer_with_unit.unit == MILES_UNIT


def test_dashboard_odometer_incomplete_values() -> None:
    assert Dashboard(telemetry=_telemetry()).odometer is None
    assert Dashboard(telemetry=_telemetry(odometer={"unit": "km"})).odometer is None
    assert Dashboard(telemetry=_telemetry(odometer={"value": 5})).odometer is None


def test_dashboard_battery_level_sources() -> None:
    both = Dashboard(
        telemetry=_telemetry(batteryLevel=11),
        electric=_electric_response(batteryLevel=77),
    )
    assert both.battery_level == 77
    telemetry_only = Dashboard(
        telemetry=_telemetry(batteryLevel=11), electric=_electric_response()
    )
    assert telemetry_only.battery_level == 11
    neither = Dashboard(telemetry=_telemetry(), electric=_electric_response())
    assert neither.battery_level is None


def test_dashboard_fuel_range_sources() -> None:
    electric = Dashboard(electric=_electric_response(fuelRange=_km(300)))
    assert electric.fuel_range == 300
    wu = electric.fuel_range_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (300, KILOMETERS_UNIT)

    # incomplete electric fuel range falls through to telemetry (fuel-only car)
    fallback = Dashboard(
        electric=_electric_response(fuelRange={"unit": "km"}),
        telemetry=_telemetry(distanceToEmpty=_km(250)),
    )
    assert fallback.fuel_range == 250

    # telemetry with battery is not a fuel-only vehicle
    hybrid = Dashboard(telemetry=_telemetry(batteryLevel=50, distanceToEmpty=_km(250)))
    assert hybrid.fuel_range is None

    # incomplete telemetry DTE
    assert (
        Dashboard(telemetry=_telemetry(distanceToEmpty={"unit": "km"})).fuel_range
        is None
    )
    assert (
        Dashboard(telemetry=_telemetry(distanceToEmpty={"value": 1})).fuel_range is None
    )


def test_dashboard_battery_range_sources() -> None:
    explicit = Dashboard(electric=_electric_response(evRange=_km(40)))
    assert explicit.battery_range == 40
    wu = explicit.battery_range_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (40, KILOMETERS_UNIT)

    fallback = Dashboard(
        electric=_electric_response(evRange={"unit": "km"}),
        telemetry=_telemetry(batteryLevel=50, distanceToEmpty=_km(120)),
    )
    assert fallback.battery_range == 120

    assert (
        Dashboard(telemetry=_telemetry(distanceToEmpty=_km(120))).battery_range is None
    )
    assert (
        Dashboard(
            telemetry=_telemetry(batteryLevel=50, distanceToEmpty={"unit": "km"})
        ).battery_range
        is None
    )
    assert (
        Dashboard(
            telemetry=_telemetry(batteryLevel=50, distanceToEmpty={"value": 3})
        ).battery_range
        is None
    )


def test_dashboard_battery_range_with_ac() -> None:
    dash = Dashboard(electric=_electric_response(evRangeWithAc=_km(35)))
    assert dash.battery_range_with_ac == 35
    wu = dash.battery_range_with_ac_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (35, KILOMETERS_UNIT)
    assert Dashboard(electric=_electric_response()).battery_range_with_ac is None
    assert (
        Dashboard(
            electric=_electric_response(evRangeWithAc={"unit": "km"})
        ).battery_range_with_ac
        is None
    )
    assert (
        Dashboard(
            electric=_electric_response(evRangeWithAc={"value": 1})
        ).battery_range_with_ac
        is None
    )


def test_dashboard_range_combinations() -> None:
    hybrid = Dashboard(
        electric=_electric_response(fuelRange=_km(300), evRangeWithAc=_km(30))
    )
    assert hybrid.range == 330
    wu = hybrid.range_with_unit
    assert wu is not None
    assert (wu.value, wu.unit) == (330, KILOMETERS_UNIT)

    assert Dashboard(electric=_electric_response(fuelRange=_km(300))).range == 300
    assert Dashboard(electric=_electric_response(evRangeWithAc=_km(30))).range == 30


def test_dashboard_range_falls_back_to_telemetry() -> None:
    # hybrid telemetry (has battery level): neither fuel nor EV derivable
    dash = Dashboard(telemetry=_telemetry(batteryLevel=50, distanceToEmpty=_km(200)))
    assert dash.range == 200
    assert Dashboard(telemetry=_telemetry()).range is None
    assert Dashboard(telemetry=_telemetry(distanceToEmpty={"unit": "km"})).range is None
    assert (
        Dashboard(
            telemetry=_telemetry(batteryLevel=1, distanceToEmpty={"value": 2})
        ).range
        is None
    )


def test_dashboard_charging_fields_and_health() -> None:
    dash = Dashboard(
        electric=_electric_response(
            chargingStatus="charging",
            remainingChargeTime=0,
            chargingSchedules=[
                {
                    "id": 1,
                    "enabled": True,
                    "type": "startOnly",
                    "startTime": {"hour": 1, "minute": 0},
                    "days": {"mon": 1},
                }
            ],
        ),
        health=_health(warning=["oil"]),
    )
    assert dash.charging_status == "charging"
    assert dash.remaining_charge_time == timedelta(0)
    assert dash.charging_schedules is not None
    assert dash.charging_schedules[0].id == 1
    assert dash.warning_lights == ["oil"]

    no_time = Dashboard(electric=_electric_response(chargingStatus="none"))
    assert no_time.remaining_charge_time is None
    assert Dashboard(health=_health()).warning_lights is None
    assert Dashboard(
        electric=_electric_response(remainingChargeTime=5)
    ).remaining_charge_time == timedelta(minutes=5)
