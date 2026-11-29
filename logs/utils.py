from datetime import timedelta

from django.utils import timezone

from .models import DailyEntry


def get_current_streak(user):
    """Number of consecutive days with an entry, ending today (or yesterday)."""
    dates = set(DailyEntry.objects.filter(user=user).values_list("date", flat=True))
    if not dates:
        return 0

    today = timezone.localdate()
    day = today if today in dates else today - timedelta(days=1)

    streak = 0
    while day in dates:
        streak += 1
        day -= timedelta(days=1)
    return streak
