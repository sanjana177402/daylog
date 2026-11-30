from django.contrib import messages
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .calendar_utils import build_month, parse_month
from .forms import CommentForm
from .models import ActivityEvent, DailyEntry, FriendLink
from .permissions import get_shared_link_or_404, get_shared_owner_or_404


# ---------- calendars ----------
@login_required
@require_GET
def calendar_view(request):
    today = timezone.localdate()
    year, month = parse_month(request.GET.get("month"), today)
    entries = DailyEntry.objects.filter(user=request.user)
    context = build_month(entries, year, month, today)
    context.update({"mode": "own", "owner": request.user})
    return render(request, "logs/calendar.html", context)


@login_required
@require_GET
def friend_calendar(request, username):
    link = get_shared_link_or_404(request.user, username)
    owner = link.owner

    today = timezone.localdate()
    year, month = parse_month(request.GET.get("month"), today)
    # Friends never see private days.
    entries = DailyEntry.objects.filter(user=owner, is_private=False)

    # Only changes made after this friend got access are shown to them.
    events = ActivityEvent.objects.filter(owner=owner, created_at__gte=link.accepted_at)
    notices = {}
    for event in events.filter(
        entry_date__year=year, entry_date__month=month
    ).order_by("created_at"):
        notices[event.entry_date] = event  # latest event for a date wins

    context = build_month(entries, year, month, today, notices=notices)
    context.update({"mode": "friend", "owner": owner, "activity": events[:10]})
    return render(request, "logs/calendar.html", context)


@login_required
@require_GET
def friend_entry_detail(request, username, date):
    owner = get_shared_owner_or_404(request.user, username)
    entry = get_object_or_404(DailyEntry, user=owner, date=date, is_private=False)
    # A friend sees their own comments and the owner's replies, never other friends' comments.
    comments = entry.comments.filter(Q(author=request.user) | Q(author=owner)).select_related("author")
    context = {
        "entry": entry,
        "owner": owner,
        "comments": comments,
        "comment_form": CommentForm(),
        "mode": "friend",
    }
    return render(request, "logs/friend_entry_detail.html", context)


# ---------- friends page ----------
@login_required
@require_GET
def friends_page(request):
    pending = FriendLink.objects.filter(owner=request.user, status=FriendLink.PENDING)
    invites = []
    for link in pending:
        link.url = request.build_absolute_uri(reverse("invite_accept", args=[link.invite_token]))
        invites.append(link)

    context = {
        "invites": invites,
        "viewers": FriendLink.objects.filter(
            owner=request.user, status=FriendLink.ACCEPTED
        ).select_related("viewer"),
        "shared_with_me": FriendLink.objects.filter(
            viewer=request.user, status=FriendLink.ACCEPTED
        ).select_related("owner"),
        "valid_days": FriendLink.INVITE_VALID_DAYS,
    }
    return render(request, "logs/friends.html", context)


@login_required
@require_POST
def invite_create(request):
    active = [
        link
        for link in FriendLink.objects.filter(owner=request.user, status=FriendLink.PENDING)
        if not link.is_expired
    ]
    if len(active) >= FriendLink.MAX_PENDING_INVITES:
        messages.error(
            request,
            f"You already have {FriendLink.MAX_PENDING_INVITES} open invites. "
            "Remove one before creating another.",
        )
        return redirect("friends")

    FriendLink.objects.create(owner=request.user)
    messages.success(request, "Invite link created. Copy it and send it to your friend.")
    return redirect("friends")


@login_required
def invite_accept(request, token):
    link = get_object_or_404(FriendLink, invite_token=token)

    if link.status != FriendLink.PENDING:
        return render(
            request,
            "logs/invite_invalid.html",
            {"reason": "This invite has already been used."},
            status=410,
        )
    if link.is_expired:
        return render(
            request,
            "logs/invite_invalid.html",
            {"reason": "This invite has expired. Ask your friend to send a new one."},
            status=410,
        )
    if link.owner == request.user:
        messages.error(request, "That's your own invite link. Send it to your friend instead.")
        return redirect("friends")

    already = FriendLink.objects.filter(
        owner=link.owner, viewer=request.user, status=FriendLink.ACCEPTED
    ).exists()
    if already:
        messages.info(request, f"You can already view {link.owner.username}'s log.")
        return redirect("friend_calendar", username=link.owner.username)

    if request.method == "POST":
        link.accept(request.user)
        messages.success(request, f"You can now view {link.owner.username}'s log.")
        return redirect("friend_calendar", username=link.owner.username)

    return render(request, "logs/invite_accept.html", {"link": link})


@login_required
@require_POST
def link_toggle_email(request, pk):
    """Only the viewer can switch their own activity emails on or off."""
    link = get_object_or_404(
        FriendLink, pk=pk, viewer=request.user, status=FriendLink.ACCEPTED
    )
    link.notify_by_email = not link.notify_by_email
    link.save(update_fields=["notify_by_email"])
    state = "on" if link.notify_by_email else "off"
    messages.success(request, f"Email alerts for {link.owner.username} are now {state}.")
    return redirect("friends")


@login_required
@require_POST
def link_remove(request, pk):
    """The owner can revoke access; the viewer can stop following. Pending invites too."""
    link = get_object_or_404(FriendLink, pk=pk)
    if request.user not in (link.owner, link.viewer):
        # Don't reveal that this link exists.
        return redirect("friends")
    link.delete()
    messages.success(request, "Removed.")
    return redirect("friends")
