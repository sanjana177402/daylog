from datetime import timedelta

from django.utils import timezone

from .models import DailyEntry


def streaks_from_dates(dates, today):
    """
    Return (current_streak, longest_streak) for a collection of dates.
    The current streak counts back from today, or from yesterday if today
    isn't logged yet (so it doesn't reset in the middle of the day).
    """
    dates = set(dates)
    if not dates:
        return 0, 0

    day = today if today in dates else today - timedelta(days=1)
    current = 0
    while day in dates:
        current += 1
        day -= timedelta(days=1)

    longest = run = 0
    previous = None
    for d in sorted(dates):
        run = run + 1 if previous and (d - previous).days == 1 else 1
        longest = max(longest, run)
        previous = d
    return current, longest


def get_current_streak(user):
    dates = DailyEntry.objects.filter(user=user).values_list("date", flat=True)
    return streaks_from_dates(dates, timezone.localdate())[0]
