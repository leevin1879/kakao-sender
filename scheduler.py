"""Seoul-time scheduling helpers."""
import re
from datetime import datetime, time as dt_time

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

SEOUL_TZ = ZoneInfo("Asia/Seoul") if ZoneInfo else None


def seoul_now():
    if SEOUL_TZ:
        return datetime.now(SEOUL_TZ)
    return datetime.now()


def parse_hhmm(value):
    text = str(value or "").strip()
    match = re.match(r"^([01]?\d|2[0-3]):([0-5]\d)$", text)
    if not match:
        return None
    return dt_time(int(match.group(1)), int(match.group(2)))


def is_time_in_window(now_value, start_value, end_value):
    start_time = parse_hhmm(start_value)
    end_time = parse_hhmm(end_value)
    if not start_time or not end_time:
        return False
    current = now_value.time()
    if start_time <= end_time:
        return start_time <= current < end_time
    return current >= start_time or current < end_time


def is_time_after_window_end(now_value, start_value, end_value):
    start_time = parse_hhmm(start_value)
    end_time = parse_hhmm(end_value)
    if not start_time or not end_time:
        return False
    current = now_value.time()
    if start_time <= end_time:
        return current >= end_time
    return end_time <= current < start_time

