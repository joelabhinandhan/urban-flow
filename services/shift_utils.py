from datetime import timedelta


def correct_stale_shift_start(start_dt, end_dt):
    """
    Corrects a shift start datetime that was stored with a stale
    PM-shifted morning start time (e.g. a "6-2" roster shift once stored
    as 18:00 -> 14:00 instead of 06:00 -> 14:00).

    Single-digit roster start hours (1-9) are always AM. If the stored
    start hour is in the afternoon/evening (13-23) but reading it back as
    a 12-hour clock value gives an hour LATER than the end hour read the
    same way, the start was stored 12 hours late and needs shifting back.
    Subtracting 12 hours never crosses a date boundary for hours 13-23.
    """
    start_hour = start_dt.hour
    end_hour = end_dt.hour

    if 13 <= start_hour <= 23:
        raw_start = start_hour - 12
        raw_end = end_hour % 12 or 12
        if raw_end < raw_start:
            return start_dt - timedelta(hours=12)

    return start_dt


def parse_shift_hours(shift_str):
    """
    Converts a roster shift string like "6-2" or "2-10" into 24-hour
    start/end hours.

    Roster shifts are written as bare hour numbers (1-12) with no AM/PM
    marker, so the hours have to be inferred:

    - If the end hour is LESS than the start hour (e.g. "6-2"), it's a
      same-day shift starting in the morning: the start hour stays as-is
      (AM) and the end hour crosses into the afternoon/evening
      (6-2 -> 06:00-14:00).
    - Otherwise, for start hours below 12, it's a PM shift: both hours
      shift into the afternoon/evening (2-10 -> 14:00-22:00,
      4-12 -> 16:00-00:00).
    - Start hours of 10-12 are assumed to be AM/noon (10-6 -> 10:00-18:00)
      since the roster gives no further context to disambiguate from an
      overnight 10pm-6am shift.
    """
    parts = shift_str.split('-')
    start_hour = int(parts[0])
    end_hour = int(parts[1])

    if end_hour < start_hour:
        end_hour += 12
    elif start_hour < 12:
        start_hour += 12
        end_hour = (end_hour + 12) % 24

    return start_hour, end_hour
