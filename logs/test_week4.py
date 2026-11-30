from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Comment, DailyEntry, FriendLink
from .stats import build_stats
from .utils import get_current_streak, streaks_from_dates

User = get_user_model()


def entry(user, d=None, **kw):
    return DailyEntry.objects.create(
        user=user, date=d or timezone.localdate(), summary=kw.pop("summary", "A day"), **kw
    )


class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("mochi", "mochi@example.com", "pass12345")
        self.friend = User.objects.create_user("friend", "friend@example.com", "pass12345")
        self.other = User.objects.create_user("other", "other@example.com", "pass12345")
        self.stranger = User.objects.create_user("stranger", "s@example.com", "pass12345")
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password="pass12345")

    def share_with(self, viewer):
        link = FriendLink.objects.create(owner=self.owner)
        link.accept(viewer)
        return link


# ---------------- streak helper ----------------
class StreakHelperTests(TestCase):
    def test_empty(self):
        self.assertEqual(streaks_from_dates([], date(2026, 11, 29)), (0, 0))

    def test_current_and_longest(self):
        today = date(2026, 11, 29)
        dates = [today - timedelta(days=i) for i in (0, 1, 2)] + [
            today - timedelta(days=i) for i in (10, 11, 12, 13, 14)
        ]
        self.assertEqual(streaks_from_dates(dates, today), (3, 5))

    def test_current_survives_until_end_of_today(self):
        today = date(2026, 11, 29)
        dates = [today - timedelta(days=1), today - timedelta(days=2)]
        self.assertEqual(streaks_from_dates(dates, today)[0], 2)

    def test_broken_streak(self):
        today = date(2026, 11, 29)
        self.assertEqual(streaks_from_dates([today - timedelta(days=3)], today), (0, 1))


# ---------------- stats calculations ----------------
class BuildStatsTests(Base):
    def test_empty_stats(self):
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        self.assertEqual(s["days_logged"], 0)
        self.assertEqual(s["total_hours"], 0)
        self.assertEqual(s["avg_hours"], 0)
        self.assertIsNone(s["best_day"])
        self.assertIsNone(s["best_weekday"])
        self.assertEqual(len(s["last_30"]), 30)
        self.assertEqual(len(s["weeks"]), 8)
        self.assertEqual(len(s["weekday_avgs"]), 7)

    def test_totals_best_day_and_streaks(self):
        entry(self.owner, self.today, study_hours=2, mood="great")
        entry(self.owner, self.today - timedelta(days=1), study_hours=4.5, mood="good")
        entry(self.owner, self.today - timedelta(days=5), study_hours=1, mood="great")
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        self.assertEqual(s["days_logged"], 3)
        self.assertAlmostEqual(s["total_hours"], 7.5)
        self.assertAlmostEqual(s["avg_hours"], 2.5)
        self.assertEqual(s["best_day"]["date"], self.today - timedelta(days=1))
        self.assertEqual((s["current_streak"], s["longest_streak"]), (2, 2))

    def test_last_30_window_and_percentages(self):
        entry(self.owner, self.today, study_hours=4)
        entry(self.owner, self.today - timedelta(days=1), study_hours=2)
        entry(self.owner, self.today - timedelta(days=40), study_hours=9)  # outside window
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        days = s["last_30"]
        self.assertEqual(days[-1]["date"], self.today)
        self.assertEqual(days[0]["date"], self.today - timedelta(days=29))
        self.assertEqual(days[-1]["pct"], 100)
        self.assertEqual(days[-2]["pct"], 50)
        self.assertFalse(days[0]["logged"])
        self.assertAlmostEqual(s["last_30_total"], 6)

    def test_weeks_group_monday_to_sunday(self):
        monday = self.today - timedelta(days=self.today.weekday())
        entry(self.owner, monday, study_hours=3)
        entry(self.owner, monday - timedelta(days=1), study_hours=2)  # previous Sunday
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        self.assertEqual(s["weeks"][-1]["start"], monday)
        self.assertAlmostEqual(s["weeks"][-1]["hours"], 3)
        self.assertAlmostEqual(s["weeks"][-2]["hours"], 2)

    def test_weekday_average_and_best_weekday(self):
        # two Mondays (2h and 4h) and one Tuesday (1h)
        monday = self.today - timedelta(days=self.today.weekday())
        entry(self.owner, monday, study_hours=4)
        entry(self.owner, monday - timedelta(days=7), study_hours=2)
        entry(self.owner, monday + timedelta(days=1) - timedelta(days=7), study_hours=1)
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        self.assertAlmostEqual(s["weekday_avgs"][0]["avg"], 3)
        self.assertAlmostEqual(s["weekday_avgs"][1]["avg"], 1)
        self.assertEqual(s["best_weekday"], "Monday")

    def test_moods_counts_and_percent(self):
        entry(self.owner, self.today, mood="great")
        entry(self.owner, self.today - timedelta(days=1), mood="great")
        entry(self.owner, self.today - timedelta(days=2), mood="low")
        entry(self.owner, self.today - timedelta(days=3), mood="okay")
        s = build_stats(DailyEntry.objects.filter(user=self.owner), self.today)
        moods = {m["key"]: m for m in s["moods"]}
        self.assertEqual(moods["great"]["count"], 2)
        self.assertEqual(moods["great"]["pct"], 50)
        self.assertEqual(moods["bad"]["count"], 0)

    def test_get_current_streak_still_works(self):
        entry(self.owner, self.today)
        entry(self.owner, self.today - timedelta(days=1))
        self.assertEqual(get_current_streak(self.owner), 2)


# ---------------- stats pages ----------------
class StatsViewTests(Base):
    def test_own_stats_page(self):
        entry(self.owner, self.today, study_hours=2)
        self.login(self.owner)
        resp = self.client.get(reverse("stats"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Last 30 days")
        self.assertEqual(resp.context["days_logged"], 1)

    def test_empty_stats_page_renders(self):
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("stats")), "Nothing to chart yet")

    def test_stats_requires_login(self):
        self.assertEqual(self.client.get(reverse("stats")).status_code, 302)

    def test_own_stats_only_count_own_entries(self):
        entry(self.friend, self.today, study_hours=8)
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("stats")).context["days_logged"], 0)

    def test_friend_stats_exclude_private_days(self):
        self.share_with(self.friend)
        entry(self.owner, self.today, study_hours=2)
        entry(self.owner, self.today - timedelta(days=1), study_hours=9, is_private=True)
        self.login(self.friend)
        resp = self.client.get(reverse("friend_stats", args=["mochi"]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["days_logged"], 1)
        self.assertAlmostEqual(resp.context["total_hours"], 2)

    def test_stranger_cannot_see_friend_stats(self):
        self.share_with(self.friend)
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("friend_stats", args=["mochi"])).status_code, 404)

    def test_pending_invite_cannot_see_stats(self):
        FriendLink.objects.create(owner=self.owner)
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("friend_stats", args=["mochi"])).status_code, 404)


# ---------------- comments ----------------
class CommentTests(Base):
    def setUp(self):
        super().setUp()
        self.share_with(self.friend)
        self.entry = entry(self.owner, self.today - timedelta(days=1), summary="Public day")
        self.private = entry(self.owner, self.today - timedelta(days=2), is_private=True)
        self.friend_url = reverse("comment_create_friend", args=["mochi", self.entry.date])
        self.own_url = reverse("comment_create_own", args=[self.entry.date])

    def test_friend_can_comment_and_owner_is_emailed(self):
        self.login(self.friend)
        resp = self.client.post(self.friend_url, {"text": "Great job!"})
        self.assertRedirects(resp, reverse("friend_entry_detail", args=["mochi", self.entry.date]))
        c = Comment.objects.get()
        self.assertEqual((c.author, c.entry, c.text), (self.friend, self.entry, "Great job!"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["mochi@example.com"])
        self.assertIn("friend commented on your entry", mail.outbox[0].subject)

    def test_owner_reply_emails_the_friend_who_commented(self):
        self.login(self.friend)
        self.client.post(self.friend_url, {"text": "Hi"})
        mail.outbox.clear()
        self.login(self.owner)
        self.client.post(self.own_url, {"text": "Thanks!"})
        self.assertEqual([m.to[0] for m in mail.outbox], ["friend@example.com"])

    def test_owner_comment_with_no_other_commenters_sends_nothing(self):
        self.login(self.owner)
        self.client.post(self.own_url, {"text": "Note to self"})
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Comment.objects.count(), 1)

    def test_email_off_means_no_reply_email(self):
        self.login(self.friend)
        self.client.post(self.friend_url, {"text": "Hi"})
        FriendLink.objects.filter(viewer=self.friend).update(notify_by_email=False)
        mail.outbox.clear()
        self.login(self.owner)
        self.client.post(self.own_url, {"text": "Reply"})
        self.assertEqual(len(mail.outbox), 0)

    def test_stranger_cannot_comment(self):
        self.login(self.stranger)
        self.assertEqual(self.client.post(self.friend_url, {"text": "Hi"}).status_code, 404)
        self.assertEqual(Comment.objects.count(), 0)

    def test_cannot_comment_on_private_day(self):
        self.login(self.friend)
        url = reverse("comment_create_friend", args=["mochi", self.private.date])
        self.assertEqual(self.client.post(url, {"text": "Hi"}).status_code, 404)

    def test_friend_cannot_use_owner_comment_route(self):
        self.login(self.friend)
        self.assertEqual(self.client.post(self.own_url, {"text": "Hi"}).status_code, 404)

    def test_comment_requires_post(self):
        self.login(self.friend)
        self.assertEqual(self.client.get(self.friend_url).status_code, 405)

    def test_blank_and_too_long_rejected(self):
        self.login(self.friend)
        self.client.post(self.friend_url, {"text": "   "})
        self.client.post(self.friend_url, {"text": "x" * (Comment.MAX_LENGTH + 1)})
        self.assertEqual(Comment.objects.count(), 0)

    def test_hourly_limit(self):
        self.login(self.friend)
        for i in range(Comment.MAX_PER_HOUR + 3):
            self.client.post(self.friend_url, {"text": f"msg {i}"})
        self.assertEqual(Comment.objects.count(), Comment.MAX_PER_HOUR)

    def test_html_in_comment_is_escaped(self):
        self.login(self.friend)
        self.client.post(self.friend_url, {"text": "<script>alert(1)</script>"})
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.entry.date]))
        self.assertNotContains(resp, "<script>alert(1)</script>")
        self.assertContains(resp, "&lt;script&gt;")

    def test_friend_sees_own_comments_and_owner_replies_but_not_other_friends(self):
        FriendLink.objects.create(owner=self.owner).accept(self.other)
        Comment.objects.create(entry=self.entry, author=self.friend, text="from friend")
        Comment.objects.create(entry=self.entry, author=self.other, text="from other friend")
        Comment.objects.create(entry=self.entry, author=self.owner, text="from owner")
        self.login(self.friend)
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.entry.date]))
        self.assertContains(resp, "from friend")
        self.assertContains(resp, "from owner")
        self.assertNotContains(resp, "from other friend")

    def test_owner_sees_all_comments(self):
        FriendLink.objects.create(owner=self.owner).accept(self.other)
        Comment.objects.create(entry=self.entry, author=self.friend, text="one")
        Comment.objects.create(entry=self.entry, author=self.other, text="two")
        self.login(self.owner)
        resp = self.client.get(reverse("entry_detail", args=[self.entry.date]))
        self.assertContains(resp, "one")
        self.assertContains(resp, "two")

    def test_comments_hidden_when_day_becomes_private(self):
        Comment.objects.create(entry=self.entry, author=self.friend, text="visible?")
        DailyEntry.objects.filter(pk=self.entry.pk).update(is_private=True)
        self.login(self.friend)
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.entry.date]))
        self.assertEqual(resp.status_code, 404)

    def test_removed_friend_cannot_comment(self):
        FriendLink.objects.filter(viewer=self.friend).delete()
        self.login(self.friend)
        self.assertEqual(self.client.post(self.friend_url, {"text": "Hi"}).status_code, 404)

    def test_comments_deleted_with_entry(self):
        Comment.objects.create(entry=self.entry, author=self.friend, text="bye")
        self.login(self.owner)
        self.client.post(reverse("entry_delete", args=[self.entry.date]))
        self.assertEqual(Comment.objects.count(), 0)

    def test_email_failure_does_not_lose_comment(self):
        self.login(self.friend)
        with mock.patch("logs.notifications.send_mail", side_effect=Exception("down")):
            resp = self.client.post(self.friend_url, {"text": "Still saved"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Comment.objects.count(), 1)


class CommentDeleteTests(Base):
    def setUp(self):
        super().setUp()
        self.share_with(self.friend)
        self.entry = entry(self.owner, self.today - timedelta(days=1))
        self.c_friend = Comment.objects.create(entry=self.entry, author=self.friend, text="friend says")
        self.c_owner = Comment.objects.create(entry=self.entry, author=self.owner, text="owner says")

    def test_author_can_delete_own_comment(self):
        self.login(self.friend)
        resp = self.client.post(reverse("comment_delete", args=[self.c_friend.pk]))
        self.assertRedirects(resp, reverse("friend_entry_detail", args=["mochi", self.entry.date]))
        self.assertFalse(Comment.objects.filter(pk=self.c_friend.pk).exists())

    def test_owner_can_delete_any_comment_on_their_day(self):
        self.login(self.owner)
        resp = self.client.post(reverse("comment_delete", args=[self.c_friend.pk]))
        self.assertRedirects(resp, reverse("entry_detail", args=[self.entry.date]))
        self.assertFalse(Comment.objects.filter(pk=self.c_friend.pk).exists())

    def test_friend_cannot_delete_owners_comment(self):
        self.login(self.friend)
        self.assertEqual(self.client.post(reverse("comment_delete", args=[self.c_owner.pk])).status_code, 404)
        self.assertTrue(Comment.objects.filter(pk=self.c_owner.pk).exists())

    def test_stranger_cannot_delete(self):
        self.login(self.stranger)
        self.assertEqual(self.client.post(reverse("comment_delete", args=[self.c_friend.pk])).status_code, 404)

    def test_delete_requires_post(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("comment_delete", args=[self.c_friend.pk])).status_code, 405)

    def test_removed_friend_deleting_own_comment_goes_to_friends_page(self):
        FriendLink.objects.filter(viewer=self.friend).delete()
        self.login(self.friend)
        resp = self.client.post(reverse("comment_delete", args=[self.c_friend.pk]))
        self.assertRedirects(resp, reverse("friends"))


# ---------------- theme ----------------
class ThemeTests(Base):
    def test_toggle_and_init_script_present_for_logged_out_pages(self):
        resp = self.client.get(reverse("home"))
        self.assertContains(resp, 'id="theme-toggle"')
        self.assertContains(resp, "daylog-theme")
        self.assertContains(resp, 'data-bs-theme="light"')

    def test_toggle_present_on_app_pages(self):
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("dashboard")), 'id="theme-toggle"')

    def test_navbar_has_stats_link(self):
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("dashboard")), reverse("stats"))
