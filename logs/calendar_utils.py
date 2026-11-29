import calendar
from datetime import date


def parse_month(value, today):
    """Turn '2026-11' into (2026, 11). Falls back to the current month on bad input."""
    try:
        year_str, month_str = (value or "").split("-")
        year, month = int(year_str), int(month_str)
        date(year, month, 1)
        if not 2000 <= year <= 2100:
            raise ValueError
        return year, month
    except (ValueError, TypeError):
        return today.year, today.month


def month_label(year, month):
    return f"{year:04d}-{month:02d}"


def build_month(entries_qs, year, month, today, notices=None):
    """
    Build a Monday-first month grid.
    entries_qs must already be filtered to the right user (and to
    non-private entries when a friend is looking).
    """
    entries = {e.date: e for e in entries_qs.filter(date__year=year, date__month=month)}
    notices = notices or {}

    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        weeks.append(
            [
                {
                    "date": d,
                    "in_month": d.month == month,
                    "entry": entries.get(d) if d.month == month else None,
                    # A "deleted/hidden" marker, shown only when nothing is logged that day
                    "notice": (
                        notices.get(d) if d.month == month and d not in entries else None
                    ),
                    "is_today": d == today,
                    "is_future": d > today,
                }
                for d in week
            ]
        )

    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)

    can_go_next = (year, month) < (today.year, today.month)
    can_go_prev = (prev_year, prev_month) >= (2000, 1)

    return {
        "weeks": weeks,
        "month_start": date(year, month, 1),
        "prev": month_label(prev_year, prev_month) if can_go_prev else None,
        "next": month_label(next_year, next_month) if can_go_next else None,
        "logged_count": len(entries),
        "study_total": sum(e.study_hours for e in entries.values()),
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    }
