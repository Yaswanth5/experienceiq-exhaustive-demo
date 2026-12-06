"""Conservative checks for numbers in agent text (M4c revision 5, section 8).

Every number an agent writes must come from a stored metric that the same claim cites. Text
outside claims may hold no numbers at all. Anything unsupported or ambiguous fails.

Steps, in order:
0. Any Unicode number character other than ASCII 0-9 fails. Text is never normalised, so
   lookalike digits cannot turn into ASCII digits.
1. Exact, typed IDs known to this call (served to it, or in its task) are masked. Nothing else is.
2. ID-shaped text that is not a known ID fails.
3. Number words fail.
4. Outside claims, any remaining ASCII digit fails.
5. In claims, ranges, dates, times and spaced thousands fail; every remaining number must be a
   plain token of the form 12, 12.3, 12.34, 12%, 12.3% (at most six per claim).
6. Each token must match a metric cited in its own claim, using Decimal rounding (half up) and
   a 1% tolerance. One failing token fails the whole claim.

Codes: unsupported_number_format, unknown_identifier, number_outside_claim, too_many_numbers,
number_mismatch. Results hold codes only, never the text.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from backend.analysis.models import Metric
from backend.orchestration.tools import Served

DIGITS = "0123456789"
MASK = ""  # a private-use character: neither a letter nor a digit
TOLERANCE = Decimal("0.01")

# The left and right edges an ID must have to be masked. After it, a "." or ":" is allowed only
# when whitespace follows (a sentence-ending full stop, or "HYP-001: text"); a "." may also end the text.
_ID_BEFORE = r"(?<![A-Za-z0-9_:.\-])"
_ID_AFTER = r"(?![A-Za-z0-9_\-])(?!\.\S)(?!:(?!\s))"

LOOKALIKE_ID = r"(?<![A-Za-z0-9])(?:EV:|SES-|RUN-|MET-|CL-|ISS-|JRN-|HYP-|REC-|S[0-9])"

NUMBER_WORDS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
    "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
    "billion", "dozen", "half", "quarter", "twice", "thrice", "double", "triple", "percent",
)  # fmt: skip
NUMBER_WORD = r"(?i)\b(?:" + "|".join(NUMBER_WORDS) + r"|per\s+cent)\b"

_MONTHS = ("jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july"
           "|august|september|october|november|december")  # fmt: skip
CONTEXT_PATTERNS = (
    r"[0-9]%?\s*(?:-|‐|‑|‒|–|—|―|−|/|\bto\b|\band\b|\bor\b)\s*[0-9]",  # ranges
    r"(?i)\bbetween\b[^.;]*[0-9]",
    r"(?i)\bfrom\s+[0-9][^.;]*\bto\b",
    r"(?i)[0-9]\s*(?:am|pm|a\.m\.|p\.m\.|o'clock)\b",  # times
    r"(?i)\b(?:" + _MONTHS + r")\.?\s+[0-9]",  # dates
    r"(?i)[0-9](?:st|nd|rd|th)?\s+(?:of\s+)?(?:" + _MONTHS + r")\b",
    r"[0-9]\s[0-9]{3}\b",  # thousands separated by a space
    r"[0-9]\s+%",  # a space before the percent sign
)  # fmt: skip
TOKEN = r"(0|[1-9][0-9]*)(\.[0-9]{1,2})?(%?)"
MAX_TOKENS = 6


# --- Step 0 and step 1 ---


def has_foreign_number(text: str) -> bool:
    """Any character Unicode treats as a number, other than ASCII 0-9."""
    for ch in text:
        if ch in DIGITS:
            continue
        if unicodedata.category(ch) in ("Nd", "Nl", "No") or unicodedata.numeric(ch, None) is not None:
            return True
    return False


class Masker:
    """Masks only exact, typed IDs known to one agent call."""

    __slots__ = ("_pattern",)

    def __init__(self, served: Served, run_id: str) -> None:
        known: set[str] = {run_id}
        for values in (served.evidence_ids, served.metric_ids, served.cluster_ids, served.session_ids,
                       served.element_ids, served.rule_ids, served.issue_ids, served.journey_ids,
                       served.hypothesis_ids):  # fmt: skip
            known |= {v for v in values if v}
        ordered = sorted(known, key=lambda v: (-len(v), v))  # longest first: no partial masks
        self._pattern = _ID_BEFORE + "(?:" + "|".join(re.escape(v) for v in ordered) + ")" + _ID_AFTER

    def mask(self, text: str) -> str:
        return re.sub(self._pattern, MASK, text)


# --- Shared steps 0 to 3 ---


def _prepare(text: str, masker: Masker) -> tuple[str | None, set[str]]:
    if has_foreign_number(text):
        return None, {"unsupported_number_format"}
    masked = masker.mask(text)
    codes = set()
    if re.search(LOOKALIKE_ID, masked):
        codes.add("unknown_identifier")
    if re.search(NUMBER_WORD, masked):
        codes.add("unsupported_number_format")
    return masked, codes


def check_free_text(text: str, masker: Masker) -> set[str]:
    """Text outside claims: known IDs only, no numbers of any kind."""
    masked, codes = _prepare(text, masker)
    if masked is not None and any(ch in DIGITS for ch in masked):
        codes.add("number_outside_claim")
    return codes


# --- Step 5: tokens ---


def _strip_word(word: str) -> str:
    if word.startswith("("):
        word = word[1:]
    sentence_mark = False
    while word:
        if word[-1] in "),;":
            word = word[:-1]
        elif word[-1] in ".!?" and not sentence_mark:
            word = word[:-1]
            sentence_mark = True
        else:
            break
    return word


def number_tokens(masked: str) -> list[str] | None:
    """The plain number tokens of masked claim text, or None if any number is unsupported."""
    if any(re.search(p, masked) for p in CONTEXT_PATTERNS):
        return None
    tokens = []
    for word in masked.split():
        if not any(ch in DIGITS for ch in word):
            continue
        token = _strip_word(word)
        if not re.fullmatch(TOKEN, token):
            return None
        tokens.append(token)
    return tokens


# --- Step 6: matching ---


def _decimal(value: float | int) -> Decimal:
    return Decimal(str(value))


def _rounded(stored: Decimal, places: int) -> Decimal:
    return stored.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _close(token: Decimal, stored: Decimal) -> bool:
    if stored == 0:
        return token == 0
    return abs(token - stored) <= abs(stored) * TOLERANCE


def _rounds_to(token: Decimal, stored: Decimal, places: int) -> bool:
    return _rounded(stored, places) == token and _close(token, stored)


def _whole_fields(metric: Metric) -> list[int]:
    values = [metric.count, metric.eligible_sessions, metric.unknown_sessions,
              *metric.excluded_sessions.values(), *(metric.breakdown or {}).values()]  # fmt: skip
    values += [v for v in (metric.numerator, metric.denominator) if v is not None]
    if metric.distribution is not None:
        values.append(metric.distribution.n)
    return values


def _statistics(metric: Metric) -> list[Decimal]:
    d = metric.distribution
    if d is None:
        return []
    return [_decimal(v) for v in (d.median, d.p25, d.p75, d.minimum, d.maximum)]


def token_matches(token: str, metrics: Sequence[Metric]) -> bool:
    found = re.fullmatch(TOKEN, token)
    if found is None:
        return False
    whole, fraction, percent = found.groups()
    try:
        number = Decimal(whole + (fraction or ""))
    except InvalidOperation:  # cannot happen for a matched token; kept as a guard
        return False
    places = len(fraction) - 1 if fraction else 0
    for metric in metrics:
        value = _decimal(metric.value) if metric.value is not None else None
        if percent:
            if value is not None and places <= 1 and _rounds_to(number, value * 100, places):
                return True
        elif fraction:
            candidates = _statistics(metric) + ([value] if value is not None else [])
            if any(_rounds_to(number, s, places) for s in candidates):
                return True
        else:
            if any(number == v for v in _whole_fields(metric)):
                return True
            if any(_rounds_to(number, s, 0) for s in _statistics(metric)):
                return True
    return False


def check_claim_text(text: str, masker: Masker, cited: Iterable[Metric]) -> set[str]:
    """A claim: every number must match a metric that this claim cites."""
    masked, codes = _prepare(text, masker)
    if masked is None:
        return codes
    tokens = number_tokens(masked)
    if tokens is None:
        codes.add("unsupported_number_format")
        return codes
    if len(tokens) > MAX_TOKENS:
        codes.add("too_many_numbers")
        return codes
    metrics = list(cited)
    percent_two_places = [t for t in tokens if t.endswith("%") and re.fullmatch(r"[0-9]+\.[0-9]{2}%", t)]
    if percent_two_places:
        codes.add("unsupported_number_format")  # percentages allow at most one decimal place
    elif not all(token_matches(t, metrics) for t in tokens):
        codes.add("number_mismatch")
    return codes
