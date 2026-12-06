"""M4c Phase 2: conservative number checking (revision 5, section 8)."""

from typing import Any

import pytest

from backend.analysis.models import Metric
from backend.orchestration.numbers import (
    MAX_TOKENS,
    Masker,
    check_claim_text,
    check_free_text,
    has_foreign_number,
    number_tokens,
    token_matches,
)
from backend.orchestration.tools import Served

RUN = "RUN-ACCESS"
EV_A = "EV:SES-AAAAAA01:000007"
EV_UNSERVED = "EV:SES-AAAAAA01:000025"
SES_A = "SES-AAAAAA01"
CL = "CL-financials-unknown-S02"
ELEMENT = "fin.row.2"


def metric(metric_id: str = "MET-INT-CLICK-RESPONSE-RATE", **over: Any) -> Metric:
    data = {"metric_id": metric_id, "category": "interaction", "definition": "d", "population": "p",
            "status": "observed", "count": 3, "numerator": 3, "denominator": 12, "value": 0.25,
            "eligible_sessions": 12, "excluded_sessions": {"has_gaps": 2}, "unknown_sessions": 1,
            "breakdown": {"financials": 7}, "lower_bound": False, "small_sample": True, "evidence_ids": [EV_A]}  # fmt: skip
    return Metric.model_validate(data | over)


RATE = metric()  # value 0.25; numerator 3, denominator 12, count 3, eligible 12, excluded 2, unknown 1, breakdown 7
TWO_THIRDS = metric("MET-TWO-THIRDS", value=0.6667, numerator=2, denominator=3, count=2, eligible_sessions=3,
                    excluded_sessions={}, unknown_sessions=0, breakdown=None)  # fmt: skip
DELAY = metric("MET-TECH-DELAY", value=None, numerator=None, denominator=None, count=40, eligible_sessions=40,
               excluded_sessions={}, unknown_sessions=0, breakdown=None,
               distribution={"n": 40, "median": 1234.567, "p25": 0.4, "p75": 1500.25, "minimum": 0.1,
                             "maximum": 9000.0})  # fmt: skip
NOT_OBSERVED = metric("MET-SEARCH-SUBMITS", status="not_observed", value=None, numerator=None, denominator=None,
                      count=0, eligible_sessions=0, excluded_sessions={}, unknown_sessions=0, breakdown=None)  # fmt: skip

SERVED = Served(evidence_ids=frozenset({EV_A}), metric_ids=frozenset({RATE.metric_id, DELAY.metric_id}),
                cluster_ids=frozenset({CL}), session_ids=frozenset({SES_A}), element_ids=frozenset({ELEMENT}),
                rule_ids=frozenset({"S02"}), issue_ids=frozenset({"ISS-001"}), journey_ids=frozenset({"JRN-001"}),
                hypothesis_ids=frozenset({"HYP-001"}))  # fmt: skip
MASKER = Masker(SERVED, RUN)


def claim(text: str, *metrics: Metric) -> set[str]:
    return check_claim_text(text, MASKER, metrics or (RATE,))


# --- Matching ---


@pytest.mark.parametrize(
    ("text", "metrics"),
    [("The rate was 0.25.", (RATE,)), ("The rate was 25%.", (RATE,)), ("The rate was 25.0%.", (RATE,)),
     ("3 of 12 sessions (25%) responded.", (RATE,)), ("Counts: 3, 12, 2, 1, 7.", (RATE,)),
     ("About 0.67 of visits.", (TWO_THIRDS,)), ("About 67% of visits.", (TWO_THIRDS,)),
     ("About 66.7% of visits.", (TWO_THIRDS,)),
     ("The median was 1235 ms.", (DELAY,)), ("The median was 1234.6 ms.", (DELAY,)),
     ("The median was 1234.57 ms.", (DELAY,)), ("n was 40.", (DELAY,)), ("The upper quartile was 1500.25.", (DELAY,)),
     ("The minimum was 0.1 ms.", (DELAY,)), ("Rate 25% with median 1235.", (RATE, DELAY)),
     ("No counted events: 0 sessions.", (NOT_OBSERVED,))],
)  # fmt: skip
def test_numbers_that_match_a_cited_metric(text: str, metrics: tuple[Metric, ...]) -> None:
    assert check_claim_text(text, MASKER, metrics) == set()


@pytest.mark.parametrize(
    ("text", "metrics"),
    [("The rate was 0.3.", (RATE,)), ("The rate was 26%.", (RATE,)), ("The rate was 3%.", (RATE,)),
     ("The rate was 0.2.", (RATE,)), ("The rate was 1.", (TWO_THIRDS,)), ("About 0.7 of visits.", (TWO_THIRDS,)),
     ("The median was 1234 ms.", (DELAY,)), ("The median was 1200 ms.", (DELAY,)),
     ("The lower quartile was 1.", (DELAY,)),  # 0.4 does not round to 1; no whole field is 1
     ("The median was 1235 ms.", (RATE,)),  # a number from a metric this claim does not cite
     ("It was 25%.", (DELAY,)), ("It was 0.25.", (NOT_OBSERVED,)), ("It was 40%.", (DELAY,)),
     ("13 sessions.", (RATE,))],
)  # fmt: skip
def test_numbers_that_do_not_match(text: str, metrics: tuple[Metric, ...]) -> None:
    assert check_claim_text(text, MASKER, metrics) == {"number_mismatch"}


def test_one_bad_number_fails_the_whole_claim() -> None:
    assert claim("3 of 12 sessions (25%) responded.") == set()
    assert claim("3 of 12 sessions (26%) responded.") == {"number_mismatch"}
    assert claim("3 of 13 sessions (25%) responded.") == {"number_mismatch"}


def test_whole_numbers_never_match_the_rate() -> None:
    near_one = metric("MET-NEAR-ONE", value=0.995, numerator=None, denominator=None, count=5, eligible_sessions=5,
                      excluded_sessions={}, unknown_sessions=0, breakdown=None)  # fmt: skip
    assert not token_matches("1", [near_one])
    assert token_matches("0.99", [near_one]) is False  # 0.995 rounds half up to 1.00, not 0.99
    assert token_matches("99.5%", [near_one])


def test_percentages_allow_at_most_one_decimal_place() -> None:
    assert claim("The rate was 25.00%.") == {"unsupported_number_format"}


def test_at_most_six_numbers_per_claim() -> None:
    six = "Counts 3, 12, 2, 1, 7, 3."
    assert claim(six) == set()
    assert claim("Counts 3, 12, 2, 1, 7, 3, 12.") == {"too_many_numbers"}
    assert claim("Counts 7 and 3.") == {"unsupported_number_format"}  # read as a range
    assert MAX_TOKENS == 6


# --- Unsupported formats ---


@pytest.mark.parametrize(
    "text",
    ["-25% of visits.", "-0.25 of visits.", "−25% of visits.", "+25% of visits.", "±2 visits.",  # signs
     "1e3 visits.", "2.5E-2 of visits.",  # exponents
     "3-5 visits.", "3–5 visits.", "3/5 visits.", "3 to 5 visits.", "between 3 and 5 visits.",
     "from 3 visits to 12.", "3 or 12 visits.",  # ranges
     "On 2026-12-04 it failed.", "On 04/12 it failed.", "On Dec 4 it failed.", "On 4 December it failed.",
     "At 12:30 it failed.", "At 3 pm it failed.",  # dates and times
     "1,200 visits.", "1 200 visits.", "1'200 visits.", "1,2 visits.",  # separators
     "It cost $5.", "It took 1234ms.", "A 2x rise.", "The 1st click.",  # currency, attached units
     ".25 of visits.", "007 visits.", "0.250 of visits.", "25 % of visits."],  # precision and layout
)  # fmt: skip
def test_unsupported_formats_fail(text: str) -> None:
    assert claim(text, RATE, DELAY) == {"unsupported_number_format"}


@pytest.mark.parametrize("text", ["２５% of visits.", "x² visits.", "½ of visits.",
                                  "٣ visits.", "Ⅷ visits.", "三 visits."])  # fmt: skip
def test_non_ascii_numbers_fail(text: str) -> None:
    assert has_foreign_number(text)
    assert claim(text) == {"unsupported_number_format"}
    assert check_free_text(text, MASKER) == {"unsupported_number_format"}


@pytest.mark.parametrize(
    "text",
    ["Three sessions repeated.", "It happened twice.", "Half of the visits.", "About 25 percent.",
     "About 25 per cent.", "A double-click.", "Twenty-one visits.", "ONE visit."],
)  # fmt: skip
def test_number_words_fail(text: str) -> None:
    assert "unsupported_number_format" in claim(text)
    assert "unsupported_number_format" in check_free_text(text, MASKER)


def test_the_negative_number_loophole_is_closed() -> None:
    # The previous plan ignored numbers touching "-", so "-25%" escaped checking entirely.
    for text in ("Down -25% overall.", "It fell -25%.", "A drop of -25%.", "(-25%)", "x-25%"):
        assert claim(text) != set(), text


# --- Identifiers versus numbers ---


def test_known_ids_are_masked_exactly() -> None:
    assert claim(f"Rule S02 hit in 3 sessions ({EV_A}).") == set()
    assert claim(f"Session {SES_A} on {CL}, 3 clicks on {ELEMENT}.") == set()
    assert claim(f"On {CL}: 3 clicks.") == set()  # ":" then whitespace is allowed after a known ID
    assert claim("See ISS-001, JRN-001 and HYP-001; 3 clicks.") == set()
    assert claim("See HYP-001: 3 clicks.") == set()
    assert claim(f"Run {RUN} had 3 clicks.") == set()
    assert claim(f"Evidence {EV_A}. Then 3 clicks.") == set()  # a sentence-ending full stop is allowed


@pytest.mark.parametrize(
    "text",
    ["Rule S13 hit in 3 sessions.", f"Evidence {EV_UNSERVED} shows 3 clicks.", "Session SES-ZZZZZZ99 had 3 clicks.",
     "Metric MET-OTHER-RATE shows 3.", "CL-home-unknown-S01 had 3.", "ISS-002 had 3.", "RUN-OTHER had 3.",
     "S1 had 3."],
)  # fmt: skip
def test_lookalike_ids_are_rejected_not_masked(text: str) -> None:
    assert "unknown_identifier" in claim(text)
    assert "unknown_identifier" in check_free_text(text, MASKER)


def test_a_known_id_with_something_attached_is_not_masked() -> None:
    assert claim(f"{EV_A}-3 clicks.") != set()  # not masked, so the EV: prefix is a lookalike
    assert claim(f"{SES_A}9 had 3.") != set()
    assert claim(f"x{ELEMENT} had 3.") != set()  # "fin.row.2" not masked: the digit remains
    assert claim("Claim C1 says 3.") == {"unsupported_number_format"}  # claim IDs are never masked


def test_ids_from_other_calls_are_not_known() -> None:
    other = Masker(Served(*(frozenset() for _ in range(9))), RUN)
    assert "unknown_identifier" in check_claim_text(f"Evidence {EV_A}: 3 clicks.", other, [RATE])
    assert "number_outside_claim" in check_free_text(f"See {ELEMENT}.", other)


# --- Text outside claims ---


def test_free_text_may_hold_known_ids_but_no_numbers() -> None:
    assert check_free_text(f"Clicks on {ELEMENT} under rule S02 in {SES_A}.", MASKER) == set()
    assert check_free_text("Clicks repeated on the tab.", MASKER) == set()
    for text in ("Clicks repeated 3 times.", "Clicks repeated in 25% of visits.", "Version 1.0 of the tab."):
        assert check_free_text(text, MASKER) == {"number_outside_claim"}


def test_tokenizer_boundaries() -> None:
    assert number_tokens("(25%), 3; and 12.") == ["25%", "3", "12"]
    assert number_tokens("It was 25..") is None
    assert number_tokens("no numbers here") == []


def test_results_hold_codes_only() -> None:
    secret = "SECRET-7f3a 99"
    codes = claim(secret)
    assert codes and all(secret not in c for c in codes)


# --- O9 refinement: a colon after a known ID, followed by whitespace ---


def test_a_colon_and_whitespace_after_a_known_id_is_allowed() -> None:
    assert check_free_text("HYP-001: possible navigation issue", MASKER) == set()
    assert check_free_text(f"{SES_A}:" + chr(9) + "clicked the tab", MASKER) == set()  # a tab
    assert check_free_text(f"{CL}:" + chr(10) + "repeated clicks", MASKER) == set()  # a line break
    assert claim(f"{EV_A}: 3 clicks.") == set()
    assert claim("JRN-001: 3 of 12 sessions (25%).") == set()


@pytest.mark.parametrize(
    "text",
    ["HYP-001:possible navigation issue",  # colon followed by text
     "HYP-001:3 clicks",  # colon followed by a digit
     "See HYP-001:",  # colon at the very end: no whitespace follows
     f"{SES_A}:000025 clicked",  # a session ID made to look like evidence
     "HYP-001::x"],  # fmt: skip
)
def test_a_colon_followed_by_non_whitespace_is_not_masked(text: str) -> None:
    assert "unknown_identifier" in check_free_text(text, MASKER)


@pytest.mark.parametrize("text", ["HYP-002: possible navigation issue", "SES-ZZZZZZ99: clicked the tab",
                                  f"{EV_UNSERVED}: a click", "S13: repeated clicks"])  # fmt: skip
def test_unknown_ids_before_a_colon_are_still_rejected(text: str) -> None:
    assert "unknown_identifier" in check_free_text(text, MASKER)
    assert "unknown_identifier" in claim(text)


def test_a_fabricated_evidence_id_built_from_a_known_session_is_rejected() -> None:
    fabricated = f"EV:{SES_A}:000099"  # the session is known, this evidence ID is not
    assert "unknown_identifier" in check_free_text(f"{fabricated}: a click", MASKER)
    assert "unknown_identifier" in claim(f"Evidence {fabricated}: 3 clicks.")
