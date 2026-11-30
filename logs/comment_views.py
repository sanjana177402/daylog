from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CommentForm
from .models import Comment, DailyEntry, FriendLink
from .notifications import send_comment_emails
from .permissions import get_shared_owner_or_404


def _create_comment(request, entry, redirect_name, redirect_kwargs):
    form = CommentForm(request.POST)
    if not form.is_valid():
        error = form.errors.get("text", ["Could not post that comment."])[0]
        messages.error(request, error)
        return redirect(redirect_name, **redirect_kwargs)

    recent = Comment.objects.filter(
        author=request.user, created_at__gte=timezone.now() - timedelta(hours=1)
    ).count()
    if recent >= Comment.MAX_PER_HOUR:
        messages.error(request, "You're commenting very fast. Please wait a bit and try again.")
        return redirect(redirect_name, **redirect_kwargs)

    comment = form.save(commit=False)
    comment.entry = entry
    comment.author = request.user
    comment.save()
    send_comment_emails(comment)
    messages.success(request, "Comment posted.")
    return redirect(redirect_name, **redirect_kwargs)


@login_required
@require_POST
def comment_create_own(request, date):
    entry = get_object_or_404(DailyEntry, user=request.user, date=date)
    return _create_comment(request, entry, "entry_detail", {"date": entry.date})


@login_required
@require_POST
def comment_create_friend(request, username, date):
    owner = get_shared_owner_or_404(request.user, username)
    entry = get_object_or_404(DailyEntry, user=owner, date=date, is_private=False)
    return _create_comment(
        request, entry, "friend_entry_detail", {"username": owner.username, "date": entry.date}
    )


@login_required
@require_POST
def comment_delete(request, pk):
    """The author can delete their own comment; the day's owner can delete any on their day."""
    comment = get_object_or_404(Comment.objects.select_related("entry__user"), pk=pk)
    entry = comment.entry
    owner = entry.user
    if request.user not in (comment.author, owner):
        raise Http404("Not found")

    comment.delete()
    messages.success(request, "Comment deleted.")

    if request.user == owner:
        return redirect("entry_detail", date=entry.date)
    still_visible = not entry.is_private and FriendLink.objects.filter(
        owner=owner, viewer=request.user, status=FriendLink.ACCEPTED
    ).exists()
    if still_visible:
        return redirect("friend_entry_detail", username=owner.username, date=entry.date)
    return redirect("friends")
