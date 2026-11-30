from django.contrib import admin

from .models import DailyEntry


@admin.register(DailyEntry)
class DailyEntryAdmin(admin.ModelAdmin):
    list_display = ("user", "date", "study_hours", "mood", "is_private")
    list_filter = ("mood", "is_private", "date")
    search_fields = ("user__username", "summary", "notes")


from .models import ActivityEvent, Comment, FriendLink  # noqa: E402


@admin.register(FriendLink)
class FriendLinkAdmin(admin.ModelAdmin):
    list_display = ("owner", "viewer", "status", "created_at", "accepted_at")
    list_filter = ("status",)


@admin.register(ActivityEvent)
class ActivityEventAdmin(admin.ModelAdmin):
    list_display = ("owner", "kind", "entry_date", "created_at")
    list_filter = ("kind",)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("author", "entry", "created_at")
    search_fields = ("text", "author__username")
