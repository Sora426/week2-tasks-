"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

TASHKENT = dt.timezone(dt.timedelta(hours=5))
_EMPTY_TOKENS = {"", "-", "n/a", "na", "null", "none"}
_TWO_PLACES = Decimal("0.01")


# ---------------------------------------------------------------- T1
def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"bad amount: {value!r}")
    if isinstance(value, int):
        return Decimal(value).quantize(_TWO_PLACES)
    if isinstance(value, Decimal):
        q = value.quantize(_TWO_PLACES)
        if q != value:
            raise ValueError(f"more than 2 decimals: {value!r}")
        return q
    if not isinstance(value, str):
        raise ValueError(f"bad amount: {value!r}")

    text = value.strip()
    if text.lower() in _EMPTY_TOKENS:
        return None

    text = re.sub(r"\s", "", text)                       # all whitespace incl. U+00A0, U+202F, U+2009
    text = text.replace("$", "")
    text = re.sub(r"so'm|som|uzs|usd|kzt", "", text, flags=re.IGNORECASE)

    negative = text.startswith("-")
    if negative:
        text = text[1:]
    if not re.fullmatch(r"\d[\d.,]*", text):
        raise ValueError(f"bad amount: {value!r}")

    has_dot, has_comma = "." in text, "," in text
    if has_dot and has_comma:
        dec_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thou_sep = "," if dec_sep == "." else "."
        int_part, _, frac = text.rpartition(dec_sep)
        if dec_sep in int_part:
            raise ValueError(f"bad amount: {value!r}")
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = text.split(sep)
        if len(parts) == 2 and len(parts[1]) in (1, 2):   # decimal separator
            int_part, frac, thou_sep = parts[0], parts[1], None
        elif len(parts) == 2 and len(parts[1]) == 3 or len(parts) > 2:   # thousands separator
            int_part, frac, thou_sep = text, "", sep
        else:
            raise ValueError(f"bad amount: {value!r}")
    else:
        int_part, frac, thou_sep = text, "", None

    if thou_sep is not None and thou_sep in int_part:
        groups = int_part.split(thou_sep)
        if not (1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])):
            raise ValueError(f"bad thousands grouping: {value!r}")
        int_part = "".join(groups)
    if not int_part.isdigit() or len(frac) > 2 or (frac and not frac.isdigit()):
        raise ValueError(f"bad amount: {value!r}")

    try:
        result = Decimal(f"{int_part}.{frac or '0'}").quantize(_TWO_PLACES)
    except InvalidOperation as exc:
        raise ValueError(f"bad amount: {value!r}") from exc
    return -result if negative else result


# ---------------------------------------------------------------- T2
_RE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:\d{2})?")
_RE_DMY = re.compile(r"(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})(?::(\d{2}))?")
_RE_MDY = re.compile(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2})(?::(\d{2}))?")


def _to_text(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"bad value: {value!r}")
    text = value.strip()
    return text or None


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    text = _to_text(value)
    if text is None:
        return None
    try:
        if re.fullmatch(r"\d{9,11}", text):
            moment = dt.datetime.fromtimestamp(int(text), tz=dt.timezone.utc)
            return moment.astimezone(TASHKENT).replace(tzinfo=None)
        m = _RE_ISO.fullmatch(text)
        if m:
            y, mo, d, h, mi, s, zone = m.groups()
            naive = dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
            if zone is None:
                return naive
            if zone == "Z":
                tz = dt.timezone.utc
            else:
                sign = 1 if zone[0] == "+" else -1
                tz = dt.timezone(sign * dt.timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6])))
            return naive.replace(tzinfo=tz).astimezone(TASHKENT).replace(tzinfo=None)
        m = _RE_DMY.fullmatch(text)
        if m:
            d, mo, y, h, mi, s = m.groups()
            return dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
        m = _RE_MDY.fullmatch(text)
        if m:
            mo, d, y, h, mi, s = m.groups()
            return dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    except (ValueError, OverflowError, OSError) as exc:
        raise ValueError(f"bad datetime: {value!r}") from exc
    raise ValueError(f"bad datetime: {value!r}")


def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    text = _to_text(value)
    if text is None:
        return None
    try:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", text)
        if m:
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", text)
        if m:
            return dt.date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError as exc:
        raise ValueError(f"bad date: {value!r}") from exc
    raise ValueError(f"bad date: {value!r}")


# ---------------------------------------------------------------- T3
def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    text = _to_text(value)
    if text is None:
        return None
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(kg|g)?", text, flags=re.IGNORECASE)
    if not m:
        raise ValueError(f"bad weight: {value!r}")
    number = Decimal(m.group(1).replace(",", "."))
    if (m.group(2) or "").lower() == "g":
        number /= 1000
    return round(float(number), 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None