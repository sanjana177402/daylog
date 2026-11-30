import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone

from .models import FriendLink

logger = logging.getLogger(__name__)
User = get_user_model()


def has_viewers(owner):
    return FriendLink.objects.filter(owner=owner, status=FriendLink.ACCEPTED).exists()


def _recipient_links(owner):
    return (
        FriendLink.objects.filter(
            owner=owner, status=FriendLink.ACCEPTED, notify_by_email=True
        )
        .select_related("viewer")
        .exclude(viewer__email="")
    )


def send_event_emails(event):
    """
    Email every friend who follows event.owner (and hasn't switched emails off).
    A mail failure is logged but must never break the owner's action.
    """
    owner = event.owner
    base = settings.SITE_URL.rstrip("/")
    when = timezone.localtime(event.created_at).strftime("%d %b %Y, %I:%M %p")
    log_url = base + reverse("friend_calendar", args=[owner.username])
    settings_url = base + reverse("friends")

    sent = 0
    for link in _recipient_links(owner):
        viewer = link.viewer
        subject = f"{owner.username} {event.action_text}"
        body = (
            f"Hi {viewer.username},\n\n"
            f"{owner.username} {event.action_text} on {when}.\n"
            f"You could see that day before, so DayLog is letting you know.\n\n"
            f"View their log: {log_url}\n\n"
            f"To stop these emails, open the Friends page: {settings_url}\n"
        )
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [viewer.email])
            sent += 1
        except Exception:  # noqa: BLE001 - deliberately broad, see docstring
            logger.exception("Could not send activity email to user id=%s", viewer.pk)
    return sent


def send_comment_emails(comment):
    """
    A friend comments -> email the owner.
    The owner replies -> email the friends who have commented on that day
    (and still have access, with emails switched on).
    Failures are logged and never break the request.
    """
    entry = comment.entry
    owner = entry.user
    author = comment.author
    base = settings.SITE_URL.rstrip("/")
    day = f"{entry.date.day} {entry.date:%b}"
    snippet = comment.text if len(comment.text) <= 300 else comment.text[:297] + "..."

    messages_to_send = []  # (to_email, subject, body)

    if author != owner:
        if owner.email:
            url = base + reverse("entry_detail", args=[entry.date])
            messages_to_send.append(
                (
                    owner.email,
                    f"{author.username} commented on your entry for {day}",
                    f"Hi {owner.username},\n\n{author.username} wrote:\n\n\"{snippet}\"\n\n"
                    f"Open the day to reply: {url}\n",
                )
            )
    else:
        commenter_ids = (
            entry.comments.exclude(author=owner).values_list("author_id", flat=True).distinct()
        )
        links = (
            FriendLink.objects.filter(
                owner=owner,
                viewer_id__in=list(commenter_ids),
                status=FriendLink.ACCEPTED,
                notify_by_email=True,
            )
            .select_related("viewer")
            .exclude(viewer__email="")
        )
        url = base + reverse("friend_entry_detail", args=[owner.username, entry.date])
        for link in links:
            messages_to_send.append(
                (
                    link.viewer.email,
                    f"{owner.username} replied on {day}",
                    f"Hi {link.viewer.username},\n\n{owner.username} wrote:\n\n\"{snippet}\"\n\n"
                    f"Open the day: {url}\n",
                )
            )

    sent = 0
    for to_email, subject, body in messages_to_send:
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to_email])
            sent += 1
        except Exception:  # noqa: BLE001
            logger.exception("Could not send comment email")
    return sent
