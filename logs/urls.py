from django.urls import path, register_converter

from . import comment_views, friend_views, stats_views, views
from .converters import DateConverter

register_converter(DateConverter, "date")

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    # My entries
    path("entries/", views.entry_list, name="entry_list"),
    path("entries/new/", views.entry_create, name="entry_create"),
    path("entries/<date:date>/", views.entry_detail, name="entry_detail"),
    path("entries/<date:date>/edit/", views.entry_edit, name="entry_edit"),
    path("entries/<date:date>/delete/", views.entry_delete, name="entry_delete"),
    path("entries/<date:date>/comment/", comment_views.comment_create_own, name="comment_create_own"),
    path("comments/<int:pk>/delete/", comment_views.comment_delete, name="comment_delete"),
    # Calendar and stats
    path("calendar/", friend_views.calendar_view, name="calendar"),
    path("stats/", stats_views.stats_view, name="stats"),
    # Friends and invites
    path("friends/", friend_views.friends_page, name="friends"),
    path("friends/invite/", friend_views.invite_create, name="invite_create"),
    path("friends/<int:pk>/remove/", friend_views.link_remove, name="link_remove"),
    path("friends/<int:pk>/email/", friend_views.link_toggle_email, name="link_toggle_email"),
    path("invite/<str:token>/", friend_views.invite_accept, name="invite_accept"),
    # A friend's log (read-only)
    path("u/<str:username>/", friend_views.friend_calendar, name="friend_calendar"),
    path("u/<str:username>/stats/", stats_views.friend_stats, name="friend_stats"),
    path(
        "u/<str:username>/<date:date>/",
        friend_views.friend_entry_detail,
        name="friend_entry_detail",
    ),
    path(
        "u/<str:username>/<date:date>/comment/",
        comment_views.comment_create_friend,
        name="comment_create_friend",
    ),
]
