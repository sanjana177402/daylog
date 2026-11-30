from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .forms import CommentForm, EntryForm, TodayEntryForm
from .models import ActivityEvent, DailyEntry
from .notifications import has_viewers, send_event_emails
from .utils import get_current_streak


def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "home.html")


@login_required
def dashboard(request):
    today = timezone.localdate()
    entry = DailyEntry.objects.filter(user=request.user, date=today).first()
    # Read this BEFORE building the form: a ModelForm changes the instance in place.
    was_public = entry is not None and not entry.is_private

    if request.method == "POST":
        form = TodayEntryForm(request.POST, instance=entry)
        if form.is_valid():
            event = None
            with transaction.atomic():
                obj = form.save(commit=False)
                obj.user = request.user
                obj.date = today
                obj.save()
                if was_public and obj.is_private:
                    event = ActivityEvent.objects.create(
                        owner=request.user, kind=ActivityEvent.HIDDEN, entry_date=today
                    )
            if event:
                send_event_emails(event)
            if event and has_viewers(request.user):
                messages.success(request, "Today is saved. It's now hidden, and your friends can see that.")
            else:
                messages.success(request, "Today is logged.")
            return redirect("dashboard")
    else:
        form = TodayEntryForm(instance=entry)

    recent = DailyEntry.objects.filter(user=request.user).exclude(date=today)[:7]
    context = {
        "form": form,
        "today": today,
        "has_entry": entry is not None,
        "recent": recent,
        "streak": get_current_streak(request.user),
        "total_entries": DailyEntry.objects.filter(user=request.user).count(),
    }
    return render(request, "logs/dashboard.html", context)


@login_required
def entry_list(request):
    # Always filter by the logged-in user, never fetch by ID alone.
    entries = DailyEntry.objects.filter(user=request.user)
    page = Paginator(entries, 20).get_page(request.GET.get("page"))
    return render(request, "logs/entry_list.html", {"page": page})


@login_required
def entry_create(request):
    if request.method == "POST":
        form = EntryForm(request.POST, user=request.user)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.user = request.user
            entry.save()
            messages.success(request, "Entry saved.")
            return redirect("entry_detail", date=entry.date)
    else:
        initial_date = timezone.localdate()
        raw = request.GET.get("date")
        if raw:
            try:
                parsed = datetime.strptime(raw, "%Y-%m-%d").date()
                if parsed <= initial_date:
                    initial_date = parsed
            except ValueError:
                pass
        form = EntryForm(user=request.user, initial={"date": initial_date})
    return render(request, "logs/entry_form.html", {"form": form, "title": "Add a day"})


@login_required
def entry_detail(request, date):
    entry = get_object_or_404(DailyEntry, user=request.user, date=date)
    context = {
        "entry": entry,
        "comments": entry.comments.select_related("author"),
        "comment_form": CommentForm(),
        "mode": "own",
    }
    return render(request, "logs/entry_detail.html", context)


@login_required
def entry_edit(request, date):
    entry = get_object_or_404(DailyEntry, user=request.user, date=date)
    # Read these BEFORE building the form: a ModelForm changes the instance in place.
    was_public = not entry.is_private
    old_date = entry.date

    if request.method == "POST":
        form = EntryForm(request.POST, instance=entry, user=request.user)
        if form.is_valid():
            event = None
            with transaction.atomic():
                entry = form.save()
                if was_public:
                    if entry.is_private:
                        kind = ActivityEvent.HIDDEN
                    elif entry.date != old_date:
                        # Moving a visible day to another date removes the old date.
                        kind = ActivityEvent.DELETED
                    else:
                        kind = None
                    if kind:
                        event = ActivityEvent.objects.create(
                            owner=request.user, kind=kind, entry_date=old_date
                        )
            if event:
                send_event_emails(event)
            if event and has_viewers(request.user):
                messages.success(request, "Entry updated. Your friends can see that a day was removed from view.")
            else:
                messages.success(request, "Entry updated.")
            return redirect("entry_detail", date=entry.date)
    else:
        form = EntryForm(instance=entry, user=request.user)
    return render(
        request, "logs/entry_form.html", {"form": form, "title": f"Edit {entry.date:%d %b %Y}"}
    )


@login_required
@require_http_methods(["GET", "POST"])
def entry_delete(request, date):
    entry = get_object_or_404(DailyEntry, user=request.user, date=date)
    if request.method == "POST":
        was_public = not entry.is_private
        entry_date = entry.date
        event = None
        with transaction.atomic():
            entry.delete()
            if was_public:
                event = ActivityEvent.objects.create(
                    owner=request.user, kind=ActivityEvent.DELETED, entry_date=entry_date
                )
        if event and has_viewers(request.user):
            send_event_emails(event)
            messages.success(request, "Entry deleted. Your friends can see that you deleted it.")
        else:
            messages.success(request, "Entry deleted.")
        return redirect("entry_list")
    return render(request, "logs/entry_confirm_delete.html", {"entry": entry})
