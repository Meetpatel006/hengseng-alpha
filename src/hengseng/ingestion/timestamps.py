"""Timestamp normalization for the English, Korean, and Hong Kong sources."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


UTC = timezone.utc


def _now(now_utc: datetime | None) -> datetime:
    value = now_utc or datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _tz(name: str) -> timezone:
    aliases = {"KST": "Asia/Seoul", "HKT": "Asia/Hong_Kong", "UTC": "UTC"}
    try:
        zone = ZoneInfo(aliases.get(name.upper(), name))
        return zone  # type: ignore[return-value]
    except Exception:
        match = re.fullmatch(r"UTC([+-]\d{1,2})(?::?(\d{2}))?", name.upper())
        if match:
            return timezone(timedelta(hours=int(match.group(1)), minutes=int(match.group(2) or 0)))
        return UTC


def parse_to_utc(raw_text: object, default_tz: str = "UTC", now_utc: datetime | None = None) -> datetime:
    """Parse a source timestamp and always return an aware UTC datetime."""
    now = _now(now_utc)
    text = str(raw_text or "").strip()
    if not text:
        return now

    iso = text.replace("Z", "+00:00")
    try:
        value = datetime.fromisoformat(iso)
        if value.tzinfo is None:
            value = value.replace(tzinfo=_tz(default_tz))
        return value.astimezone(UTC)
    except ValueError:
        pass

    relative = re.search(
        r"(?i)(\d+)\s*(minutes?|mins?|hours?|hrs?|days?|weeks?)\s*(?:ago)?|"
        r"(\d+)\s*(분|시간|일|주)\s*전|"
        r"(\d+)\s*(分鐘?|小時?|天|週|周)\s*前",
        text,
    )
    if relative:
        amount = next((int(g) for g in relative.groups() if g and g.isdigit()), 0)
        unit = next((g for g in relative.groups()[1:] if g and not g.isdigit()), "")
        if unit.lower().startswith(("minute", "min", "분", "分鐘")):
            return now - timedelta(minutes=amount)
        if unit.lower().startswith(("hour", "hr", "시간", "小時")):
            return now - timedelta(hours=amount)
        if unit.lower().startswith(("day", "일", "天")):
            return now - timedelta(days=amount)
        return now - timedelta(weeks=amount)

    source_tz = default_tz
    if re.search(r"\d{4}\.\d{1,2}\.\d{1,2}|\d{1,2}\.\s*\d{1,2}\.", text):
        source_tz = "KST"
    elif re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?", text):
        source_tz = "HKT"
    if re.search(r"[오전오후분시간일주]|[한글]", text):
        source_tz = "KST"
    elif re.search(r"[分鐘小時天週周]", text):
        source_tz = "HKT"
    tz = _tz(source_tz)
    korean_time = re.fullmatch(r"(오전|오후)\s*(\d{1,2}):(\d{2})", text)
    if korean_time:
        hour = int(korean_time.group(2)) % 12
        if korean_time.group(1) == "오후":
            hour += 12
        return datetime(now.year, now.month, now.day, hour, int(korean_time.group(3)), tzinfo=tz).astimezone(UTC)

    formats = (
        "%Y.%m.%d %H:%M", "%Y.%m.%d %H:%M:%S", "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y.%m.%d",
    )
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=tz).astimezone(UTC)
        except ValueError:
            continue

    partial = re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{1,2}:\d{2})", text)
    if partial:
        month, day = int(partial.group(1)), int(partial.group(2))
        hour, minute = (int(v) for v in partial.group(3).split(":"))
        return datetime(now.year, month, day, hour, minute, tzinfo=tz).astimezone(UTC)
    return now


def within_lookback(dt_utc: datetime, days: int = 10, now_utc: datetime | None = None) -> bool:
    value = dt_utc if dt_utc.tzinfo else dt_utc.replace(tzinfo=UTC)
    age = _now(now_utc) - value.astimezone(UTC)
    return timedelta(hours=-18) <= age <= timedelta(days=days)
