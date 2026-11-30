from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import DailyEntry
from .permissions import get_shared_owner_or_404
from .stats import build_stats


@login_required
@require_GET
def stats_view(request):
    entries = DailyEntry.objects.filter(user=request.user)
    context = build_stats(entries, timezone.localdate())
    context.update({"mode": "own", "owner": request.user})
    return render(request, "logs/stats.html", context)


@login_required
@require_GET
def friend_stats(request, username):
    owner = get_shared_owner_or_404(request.user, username)
    # Friends only ever count public days.
    entries = DailyEntry.objects.filter(user=owner, is_private=False)
    context = build_stats(entries, timezone.localdate())
    context.update({"mode": "friend", "owner": owner})
    return render(request, "logs/stats.html", context)
