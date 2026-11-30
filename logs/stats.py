from datetime import timedelta

from .models import DailyEntry
from .utils import streaks_from_dates

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAY_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _pct(value, maximum):
    return round(value / maximum * 100) if maximum else 0


def build_stats(entries_qs, today):
    """
    Everything the stats page needs, computed from a queryset of entries that
    is already filtered to the right user (and to public entries for friends).
    """
    rows = list(entries_qs.order_by("date").values("date", "study_hours", "mood"))
    by_date = {r["date"]: float(r["study_hours"]) for r in rows}

    days_logged = len(rows)
    total_hours = sum(by_date.values())
    current_streak, longest_streak = streaks_from_dates(by_date.keys(), today)

    best_day = None
    if by_date:
        best_date = max(by_date, key=by_date.get)
        if by_date[best_date] > 0:
            best_day = {"date": best_date, "hours": by_date[best_date]}

    # ---- last 30 days ----
    window = [today - timedelta(days=i) for i in range(29, -1, -1)]
    max_day = max((by_date.get(d, 0) for d in window), default=0)
    last_30 = [
        {
            "date": d,
            "hours": by_date.get(d, 0),
            "logged": d in by_date,
            "pct": _pct(by_date.get(d, 0), max_day),
        }
        for d in window
    ]

    # ---- last 8 weeks (Monday to Sunday) ----
    this_monday = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(7, -1, -1):
        start = this_monday - timedelta(weeks=i)
        days = [start + timedelta(days=n) for n in range(7)]
        hours = sum(by_date.get(d, 0) for d in days)
        weeks.append(
            {
                "start": start,
                "hours": hours,
                "days_logged": sum(1 for d in days if d in by_date),
            }
        )
    max_week = max((w["hours"] for w in weeks), default=0)
    for w in weeks:
        w["pct"] = _pct(w["hours"], max_week)

    # ---- average hours by weekday ----
    buckets = {i: [] for i in range(7)}
    for d, hours in by_date.items():
        buckets[d.weekday()].append(hours)
    weekday_avgs = [
        {
            "label": WEEKDAYS[i],
            "avg": (sum(v) / len(v)) if v else 0,
            "days": len(v),
        }
        for i, v in buckets.items()
    ]
    max_avg = max((w["avg"] for w in weekday_avgs), default=0)
    for w in weekday_avgs:
        w["pct"] = _pct(w["avg"], max_avg)
    best_weekday = None
    if max_avg > 0:
        best_weekday = WEEKDAY_FULL[max(range(7), key=lambda i: weekday_avgs[i]["avg"])]

    # ---- moods ----
    counts = {key: 0 for key, _ in DailyEntry.MOOD_CHOICES}
    for r in rows:
        counts[r["mood"]] = counts.get(r["mood"], 0) + 1
    moods = [
        {
            "key": key,
            "label": label,
            "count": counts[key],
            "pct": _pct(counts[key], days_logged),
        }
        for key, label in DailyEntry.MOOD_CHOICES
    ]

    return {
        "days_logged": days_logged,
        "total_hours": total_hours,
        "avg_hours": (total_hours / days_logged) if days_logged else 0,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "best_day": best_day,
        "last_30": last_30,
        "last_30_total": sum(d["hours"] for d in last_30),
        "weeks": weeks,
        "weekday_avgs": weekday_avgs,
        "best_weekday": best_weekday,
        "moods": moods,
    }
