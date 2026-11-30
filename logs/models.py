import secrets
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class DailyEntry(models.Model):
    MOOD_CHOICES = [
        ("great", "😄 Great"),
        ("good", "🙂 Good"),
        ("okay", "😐 Okay"),
        ("low", "😕 Low"),
        ("bad", "😞 Bad"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entries"
    )
    date = models.DateField(default=timezone.localdate)
    summary = models.TextField(help_text="What did you do today?")
    study_hours = models.DecimalField(
        max_digits=3,
        decimal_places=1,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(24)],
    )
    mood = models.CharField(max_length=10, choices=MOOD_CHOICES, default="okay")
    notes = models.TextField(blank=True)
    is_private = models.BooleanField(
        default=False, help_text="Hide this day from friends."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "daily entries"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"], name="one_entry_per_user_per_day"
            )
        ]

    def __str__(self):
        return f"{self.user} - {self.date}"


def generate_invite_token():
    return secrets.token_urlsafe(32)


class FriendLink(models.Model):
    """
    owner shares their log with viewer (read-only).
    An invite starts as 'pending' with no viewer; when a friend opens the
    link and accepts, viewer is filled in and status becomes 'accepted'.
    """

    PENDING = "pending"
    ACCEPTED = "accepted"
    STATUS_CHOICES = [(PENDING, "Pending"), (ACCEPTED, "Accepted")]

    INVITE_VALID_DAYS = 7
    MAX_PENDING_INVITES = 5

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shared_links"
    )
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="viewable_links",
    )
    invite_token = models.CharField(
        max_length=64, unique=True, default=generate_invite_token, editable=False
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    notify_by_email = models.BooleanField(
        default=True,
        help_text="Viewer gets an email when the owner deletes or hides a day.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "viewer"],
                condition=models.Q(status="accepted"),
                name="unique_accepted_link",
            )
        ]

    def __str__(self):
        return f"{self.owner} -> {self.viewer or 'pending invite'} ({self.status})"

    @property
    def expires_at(self):
        return self.created_at + timedelta(days=self.INVITE_VALID_DAYS)

    @property
    def is_expired(self):
        return self.status == self.PENDING and timezone.now() > self.expires_at

    def accept(self, user):
        self.viewer = user
        self.status = self.ACCEPTED
        self.accepted_at = timezone.now()
        self.save(update_fields=["viewer", "status", "accepted_at"])


class ActivityEvent(models.Model):
    """
    A record that the owner removed something their friends could see.
    Only created for entries that were public at the time, so private days
    never leave a trace.
    """

    DELETED = "deleted"
    HIDDEN = "hidden"
    KIND_CHOICES = [(DELETED, "Deleted"), (HIDDEN, "Hidden")]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activity_events"
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    entry_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "created_at"])]

    def __str__(self):
        return f"{self.owner} {self.kind} {self.entry_date}"

    @property
    def action_text(self):
        verb = "deleted" if self.kind == self.DELETED else "hid"
        return f"{verb} the entry for {self.entry_date.day} {self.entry_date:%b}"


class Comment(models.Model):
    """A comment on one day's entry, by the owner or by a friend who can see it."""

    MAX_LENGTH = 500
    MAX_PER_HOUR = 10

    entry = models.ForeignKey(DailyEntry, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments"
    )
    text = models.CharField(max_length=MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} on {self.entry.date}"
