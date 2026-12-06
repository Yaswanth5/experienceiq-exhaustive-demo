"""Versioned event contract. Unknown fields and free text are always rejected."""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

from backend.tracking import vocabulary

MAX_PROPERTIES = 10
MAX_SEQUENCE = 1_000_000

# Compared after removing case and punctuation, so "Card-Number" is caught too.
FORBIDDEN_NAMES = frozenset(
    "password passwd pwd passcode token accesstoken refreshtoken authtoken sessiontoken "
    "runtoken apikey authorization auth cookie cookies secret sessionsecret email "
    "emailaddress phone phonenumber cardnumber cvv cvc iban accountnumber ssn rawinput "
    "inputvalue formvalue formvalues firstname lastname fullname address dateofbirth dob "
    "querytext searchtext html "
    # Test design and answers must never travel with an event.
    "persona personaid scenario scenarioid pair pairid seed rawseed masterseed friction "
    "frictioncode isdecoy decoy answerkey plantedcondition trueoutcome goalmet".split()
)


def _no_long_numbers(value: str) -> str:
    if re.search(r"\d{5}", value):  # could be a phone, card, or account number
        raise ValueError("contains a long number")
    return value


def _iso_text(value: object) -> object:
    # Plain numbers, and numbers in text, would be read as seconds since 1970.
    if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", value):
        raise ValueError("must be ISO 8601 text")
    return value


def _to_utc(value: datetime) -> datetime:
    if not 2020 <= value.year <= 2100:
        raise ValueError("year must be 2020 to 2100")
    return value.astimezone(UTC)


# A short code, such as "fin.tab.balance_sheet". No spaces, "@", or long numbers.
Code = Annotated[
    str,
    StringConstraints(max_length=64, pattern=r"^[a-z][a-z0-9_.-]*$"),
    AfterValidator(_no_long_numbers),
]


def _one_of(words: frozenset[str]) -> AfterValidator:
    def check(value: str) -> str:
        if value not in words:
            raise PydanticCustomError("not_in_vocabulary", "Not an approved word")
        return value

    return AfterValidator(check)


ElementId = Annotated[Code, _one_of(vocabulary.ELEMENTS)]
ErrorCode = Annotated[Code, _one_of(vocabulary.ERRORS)]
TabId = Annotated[Code, _one_of(vocabulary.TABS)]

CompanyId = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,4}[0-9]$")]
QueryCode = Annotated[str, StringConstraints(pattern=r"^(q_[0-9]{3}|unlisted)$")]
RunId = Annotated[str, StringConstraints(pattern=r"^RUN-[A-Z0-9-]{1,40}$")]
SessionId = Annotated[str, StringConstraints(pattern=r"^SES-[A-Z0-9]{6,32}$")]
UtcTime = Annotated[
    AwareDatetime,
    Field(strict=False),  # strict mode refuses text after a custom check; _iso_text guards it
    BeforeValidator(_iso_text),
    AfterValidator(_to_utc),
]

SequenceNumber = Annotated[int, Field(strict=True, ge=1, le=MAX_SEQUENCE)]
Count = Annotated[int, Field(ge=0, le=1_000_000)]
Milliseconds = Annotated[float, Field(ge=0, le=86_400_000, allow_inf_nan=False)]
Pixels = Annotated[float, Field(ge=-100_000, le=1_000_000, allow_inf_nan=False)]
Ratio = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

PageId = Literal[
    "home", "search", "quote", "company", "financials", "chart", "screener", "watchlist",
    "alerts", "compare", "news", "calendar", "dividends", "register", "market", "download",
    "learn", "support",
]  # fmt: skip
PagePath = Literal[
    "/home", "/search", "/quote", "/company", "/financials", "/chart", "/screener",
    "/watchlist", "/alerts", "/compare", "/news", "/calendar", "/dividends", "/register",
    "/market", "/download", "/learn", "/support",
]  # fmt: skip
FormId = Literal["register", "sign_in", "alert", "watchlist", "screener", "contact", "download"]
Result = Literal["success", "failure"]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, hide_input_in_errors=True
    )


# --- Allowed properties for each event type (event_dictionary.md, section 5.2) ---


class SessionStart(StrictModel):
    entry_page: PageId


class SessionEnd(StrictModel):
    reason: Literal["completed", "left", "timeout"]
    dropped_count: Count


class PageView(StrictModel):
    from_page: PageId | None
    load_ms: Milliseconds


class PageHidden(StrictModel):
    visible_ms: Milliseconds


class Click(StrictModel):
    x: Pixels
    y: Pixels
    target_kind: Literal[
        "link", "button", "tab", "input", "select", "checkbox", "row", "chart", "other"
    ]
    enabled: bool


class UiResponse(StrictModel):
    cause_event_id: UUID
    response_kind: Literal["content_change", "navigation", "message", "other"]
    delay_ms: Milliseconds


class ScrollSample(StrictModel):
    from_y: Pixels
    to_y: Pixels


class SearchSubmit(StrictModel):
    query_token: QueryCode  # a code from the invented phrase list, never the text
    query_length: Annotated[int, Field(ge=0, le=200)]


class SearchResult(StrictModel):
    result_count: Count
    latency_ms: Milliseconds


class ResultOpen(StrictModel):
    rank: Annotated[int, Field(ge=1, le=1000)]
    company_id: CompanyId


class FilterChange(StrictModel):
    filter_id: Annotated[Code, _one_of(vocabulary.FILTERS)]
    active_count: Count


class TabChange(StrictModel):
    from_tab: TabId
    to_tab: TabId


class FormStart(StrictModel):
    form_id: FormId


class FieldError(StrictModel):
    form_id: FormId
    field_id: Annotated[Code, _one_of(vocabulary.FIELDS)]
    error_code: ErrorCode


class FormSubmit(StrictModel):
    form_id: FormId
    result: Result


class RequestEnd(StrictModel):
    route_id: Annotated[Code, _one_of(vocabulary.ROUTES)]
    status: Annotated[int, Field(ge=0, le=599)]
    duration_ms: Milliseconds


class ClientError(StrictModel):
    error_code: ErrorCode
    component: Annotated[Code, _one_of(vocabulary.COMPONENTS)]


class LayoutShift(StrictModel):
    score: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
    nearby_element: ElementId | None


class ViewportCover(StrictModel):
    cover_id: ElementId
    target_id: ElementId
    cover_ratio: Ratio


class StateLoss(StrictModel):
    state_kind: Annotated[Code, _one_of(vocabulary.STATES)]
    before_count: Count
    after_count: Count


class GoalVisible(StrictModel):
    goal_type: Annotated[Code, _one_of(vocabulary.GOALS)]


class HelpOpen(StrictModel):
    source_page: PageId


class DownloadAttempt(StrictModel):
    file_kind: Literal["csv", "pdf", "other"]


class DownloadResult(StrictModel):
    result: Result
    error_code: ErrorCode | None


EVENT_PROPERTIES: dict[str, type[StrictModel]] = {
    "session_start": SessionStart,
    "session_end": SessionEnd,
    "page_view": PageView,
    "page_hidden": PageHidden,
    "click": Click,
    "ui_response": UiResponse,
    "scroll_sample": ScrollSample,
    "search_submit": SearchSubmit,
    "search_result": SearchResult,
    "result_open": ResultOpen,
    "filter_change": FilterChange,
    "tab_change": TabChange,
    "form_start": FormStart,
    "field_error": FieldError,
    "form_submit": FormSubmit,
    "request_end": RequestEnd,
    "client_error": ClientError,
    "layout_shift": LayoutShift,
    "viewport_cover": ViewportCover,
    "state_loss": StateLoss,
    "goal_visible": GoalVisible,
    "help_open": HelpOpen,
    "download_attempt": DownloadAttempt,
    "download_result": DownloadResult,
}


def _known_event_type(value: str) -> str:
    if value not in EVENT_PROPERTIES:
        raise ValueError("unsupported event type")
    return value


class Viewport(StrictModel):
    width: Annotated[int, Field(ge=1, le=20_000)]
    height: Annotated[int, Field(ge=1, le=20_000)]


class Event(StrictModel):
    """One browser event, schema version 1.0.

    Build it with model_validate_json: strict mode needs JSON input to read UUIDs
    and times. received_at is not here because only the server may set it.
    """

    event_id: UUID
    schema_version: Literal["1.0"]
    data_class: Literal["simulated"]
    source: Literal["veridane_tracker"]
    run_id: RunId
    session_id: SessionId
    sequence_number: SequenceNumber
    event_type: Annotated[str, AfterValidator(_known_event_type)]
    mono_ms: Milliseconds
    occurred_at: UtcTime
    page_path: PagePath
    page_load_id: UUID
    element_id: ElementId | None = None
    device: Literal["desktop", "mobile"]
    viewport: Viewport
    event_properties: dict[str, Any]

    @model_validator(mode="before")
    @classmethod
    def _check_names(cls, data: object) -> object:
        pending = [data]  # a list, not recursion, so deep nesting cannot crash it
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                for name in item:
                    plain = re.sub(r"[^a-z]", "", str(name).lower())
                    if plain in FORBIDDEN_NAMES:
                        raise PydanticCustomError("forbidden_property", "Forbidden property")
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        if isinstance(data, dict):
            properties = data.get("event_properties")
            if isinstance(properties, dict) and len(properties) > MAX_PROPERTIES:
                raise PydanticCustomError("too_many_properties", "Too many properties")
        return data

    @model_validator(mode="after")
    def _check_properties(self) -> Self:
        model = EVENT_PROPERTIES[self.event_type]
        try:
            checked = model.model_validate_json(json.dumps(self.event_properties))
        except ValidationError as exc:
            error = exc.errors(include_input=False, include_url=False, include_context=False)[0]
            name = str(error["loc"][0]) if error["loc"] else ""
            kind = {"extra_forbidden": "unknown_property", "missing": "missing_property"}.get(
                error["type"], "invalid_property"
            )
            # Only repeat names from our own schema, never names the caller made up.
            field = f"event_properties.{name}" if name in model.model_fields else "event_properties"
            raise PydanticCustomError(kind, "Invalid property", {"field": field}) from None
        self.event_properties.clear()
        self.event_properties.update(checked.model_dump(mode="json"))
        return self

    @property
    def page_id(self) -> str:
        return self.page_path.removeprefix("/")

    @property
    def content_sha256(self) -> str:
        """Hash of the normalised event, so equal content always matches."""
        return hashlib.sha256(canonical_json(self.model_dump(mode="json")).encode()).hexdigest()


class EventBatch(StrictModel):
    """Outer shape of a request. Each event is checked on its own later."""

    run_id: RunId
    session_id: SessionId
    events: Annotated[list[Any], Field(min_length=1)]


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


_sequence_adapter: TypeAdapter[int] = TypeAdapter(SequenceNumber)


def has_sequence_error(raw: object) -> bool:
    """Check only the sequence number, whatever else is wrong. False if not an object."""
    if not isinstance(raw, dict):
        return False
    try:
        _sequence_adapter.validate_python(raw.get("sequence_number"))
    except ValidationError:
        return True
    return False


_REASON_BY_TYPE = {
    "forbidden_property": "FORBIDDEN_PROPERTY",
    "too_many_properties": "TOO_MANY_PROPERTIES",
    "extra_forbidden": "UNKNOWN_FIELD",
    "unknown_property": "UNKNOWN_FIELD",
    "missing": "MISSING_FIELD",
    "missing_property": "MISSING_FIELD",
}
_REASON_BY_FIELD = {
    "schema_version": "UNSUPPORTED_SCHEMA_VERSION",
    "event_type": "UNSUPPORTED_EVENT_TYPE",
    "sequence_number": "INVALID_SEQUENCE",
    "occurred_at": "INVALID_TIMESTAMP",
}


def describe_error(exc: ValidationError) -> tuple[str, str]:
    """Return a reason code and a field name, with nothing the caller typed."""
    error = exc.errors(include_input=False, include_url=False)[0]
    top = str(error["loc"][0]) if error["loc"] else ""
    field = top if top in Event.model_fields else "event"
    if isinstance(context_field := error.get("ctx", {}).get("field"), str):
        field = context_field
    if top == "element_id" and error["type"] == "not_in_vocabulary":
        return "UNKNOWN_ELEMENT", field
    reason = _REASON_BY_TYPE.get(error["type"]) or _REASON_BY_FIELD.get(top, "INVALID_FIELD")
    return reason, field
