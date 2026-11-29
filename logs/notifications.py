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
