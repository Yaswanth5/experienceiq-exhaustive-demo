import json
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from backend.tracking.schemas import EVENT_PROPERTIES, Event, describe_error
from tests.event_helpers import SAMPLE_PROPERTIES, make_event


def parse(event: dict[str, Any]) -> Event:
    return Event.model_validate_json(json.dumps(event))


def reason(event: dict[str, Any]) -> tuple[str, str]:
    with pytest.raises(ValidationError) as caught:
        parse(event)
    return describe_error(caught.value)


def test_all_24_event_types_are_covered() -> None:
    assert set(SAMPLE_PROPERTIES) == set(EVENT_PROPERTIES)
    assert len(EVENT_PROPERTIES) == 24


@pytest.mark.parametrize("event_type", SAMPLE_PROPERTIES)
def test_valid_event(event_type: str) -> None:
    event = parse(make_event(2, event_type, dict(SAMPLE_PROPERTIES[event_type])))
    assert event.event_type == event_type
    assert event.page_id == "financials"


def test_times_become_utc() -> None:
    event = parse(make_event(occurred_at="2027-01-15T15:44:24.310+05:30"))
    assert event.occurred_at == datetime(2027, 1, 15, 10, 14, 24, 310000, tzinfo=UTC)
    assert event.occurred_at.tzinfo is UTC


def test_equal_events_have_equal_hashes() -> None:
    event = make_event(occurred_at="2027-01-15T10:00:00Z")
    same = event | {"occurred_at": "2027-01-15T15:30:00+05:30", "mono_ms": 100}
    assert parse(event).content_sha256 == parse(same).content_sha256
    assert parse(event).content_sha256 != parse(event | {"mono_ms": 101}).content_sha256


@pytest.mark.parametrize("field", ["event_id", "page_load_id"])
@pytest.mark.parametrize("value", ["not-a-uuid", "", 7, None])
def test_invalid_uuids(field: str, value: object) -> None:
    assert reason(make_event(**{field: value})) == ("INVALID_FIELD", field)


@pytest.mark.parametrize("value", ["hover", "CLICK", "", None, 3, ["click"]])
def test_unsupported_event_types(value: object) -> None:
    assert reason(make_event(1, event_type="click") | {"event_type": value})[0] == (
        "UNSUPPORTED_EVENT_TYPE"
    )


@pytest.mark.parametrize("field", sorted(set(Event.model_fields) - {"element_id"}))
def test_missing_fields(field: str) -> None:
    event = make_event()
    del event[field]
    assert reason(event) == ("MISSING_FIELD", field)


@pytest.mark.parametrize(
    "value",
    [
        "2027-01-15T10:14:24",  # no time zone
        "2027-01-15",
        "yesterday",
        1800000000,
        "1800000000",
        None,
        "0001-01-01T00:00:00+14:00",
        "9999-12-31T23:59:59-14:00",
    ],
)
def test_invalid_timestamps(value: object) -> None:
    assert reason(make_event(occurred_at=value)) == ("INVALID_TIMESTAMP", "occurred_at")


@pytest.mark.parametrize("value", [0, -1, 1.5, 2.0, "2", True, None, 10**30])
def test_invalid_sequence_numbers(value: object) -> None:
    event = make_event() | {"sequence_number": value}
    assert reason(event) == ("INVALID_SEQUENCE", "sequence_number")


@pytest.mark.parametrize("value", ["0.9", "1.1", 1.0, None])
def test_unsupported_schema_versions(value: object) -> None:
    assert reason(make_event(schema_version=value))[0] == "UNSUPPORTED_SCHEMA_VERSION"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("data_class", "real"),
        ("source", "curl"),
        ("session_id", "abc"),
        ("run_id", "RUN-lower"),
        ("page_path", "/financials?email=a@b.test"),
        ("page_path", "https://example.test/"),
        ("element_id", "has spaces"),
        ("element_id", "a@b.test"),
        ("element_id", "x" * 65),
        ("element_id", "card4111111111111111"),
        ("device", "tablet"),
        ("viewport", {"width": 0, "height": 900}),
        ("mono_ms", -1),
        ("mono_ms", "100"),
    ],
)
def test_other_bad_fields(field: str, value: object) -> None:
    assert reason(make_event(**{field: value})) == ("INVALID_FIELD", field)


@pytest.mark.parametrize(
    "name",
    [
        "password", "token", "authorization", "email", "phone", "card_number", "raw_input",
        "Password", "CARD-NUMBER", "cardNumber", "access_token", "cookie", "session_secret",
    ],
)  # fmt: skip
@pytest.mark.parametrize("where", ["top", "properties", "nested"])
def test_forbidden_names(name: str, where: str) -> None:
    event = make_event()
    if where == "top":
        event[name] = "x"
    elif where == "properties":
        event["event_properties"][name] = "x"
    else:
        event["event_properties"]["entry_page"] = [{"deep": {name: "x"}}]
    assert reason(event)[0] == "FORBIDDEN_PROPERTY"


def test_unknown_names_are_rejected_and_not_repeated() -> None:
    assert reason(make_event(jane_doe="x")) == ("UNKNOWN_FIELD", "event")
    event = make_event()
    event["event_properties"]["jane_doe"] = "x"
    assert reason(event) == ("UNKNOWN_FIELD", "event_properties")


def test_client_cannot_set_received_at() -> None:
    assert reason(make_event(received_at="2027-01-15T10:00:00Z"))[0] == "UNKNOWN_FIELD"


def test_too_many_properties() -> None:
    event = make_event(event_properties={f"p{i}": 1 for i in range(11)})
    assert reason(event)[0] == "TOO_MANY_PROPERTIES"


def test_missing_property() -> None:
    assert reason(make_event(event_properties={})) == (
        "MISSING_FIELD",
        "event_properties.entry_page",
    )


@pytest.mark.parametrize(
    ("event_type", "changes"),
    [
        ("search_submit", {"query_token": "typed search text"}),
        ("search_submit", {"query_token": "apple"}),
        ("result_open", {"company_id": "AAPL"}),  # real-looking ticker: no digit
        ("click", {"x": "602"}),
        ("click", {"enabled": 1}),
        ("form_submit", {"form_id": "my secret form"}),
        ("viewport_cover", {"cover_ratio": 1.1}),
        ("session_end", {"dropped_count": -1}),
        ("client_error", {"error_code": "x" * 65}),
    ],
)
def test_bad_property_values(event_type: str, changes: dict[str, Any]) -> None:
    event = make_event(2, event_type, SAMPLE_PROPERTIES[event_type] | changes)
    assert reason(event) == ("INVALID_FIELD", f"event_properties.{next(iter(changes))}")


def test_errors_never_contain_the_bad_value() -> None:
    with pytest.raises(ValidationError) as caught:
        parse(make_event(element_id="private value"))
    assert "private value" not in str(caught.value)
