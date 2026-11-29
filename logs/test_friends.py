from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .calendar_utils import parse_month
from .models import DailyEntry, FriendLink

User = get_user_model()


def entry(user, date=None, **kw):
    return DailyEntry.objects.create(
        user=user, date=date or timezone.localdate(), summary=kw.pop("summary", "A day"), **kw
    )


class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("mochi", "m@example.com", "pass12345")
        self.friend = User.objects.create_user("friend", "f@example.com", "pass12345")
        self.stranger = User.objects.create_user("stranger", "s@example.com", "pass12345")
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password="pass12345")

    def link(self):
        """An accepted link: owner shares with friend."""
        link = FriendLink.objects.create(owner=self.owner)
        link.accept(self.friend)
        return link


class InviteFlowTests(Base):
    def test_owner_creates_invite(self):
        self.login(self.owner)
        resp = self.client.post(reverse("invite_create"))
        self.assertRedirects(resp, reverse("friends"))
        link = FriendLink.objects.get(owner=self.owner)
        self.assertEqual(link.status, FriendLink.PENDING)
        self.assertIsNone(link.viewer)
        self.assertGreaterEqual(len(link.invite_token), 40)

    def test_invite_creation_requires_post(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("invite_create")).status_code, 405)

    def test_pending_invite_limit(self):
        self.login(self.owner)
        for _ in range(FriendLink.MAX_PENDING_INVITES + 2):
            self.client.post(reverse("invite_create"))
        self.assertEqual(
            FriendLink.objects.filter(owner=self.owner).count(), FriendLink.MAX_PENDING_INVITES
        )

    def test_friend_accepts_invite(self):
        link = FriendLink.objects.create(owner=self.owner)
        self.login(self.friend)
        url = reverse("invite_accept", args=[link.invite_token])
        self.assertContains(self.client.get(url), "wants to share their log")
        resp = self.client.post(url)
        self.assertRedirects(resp, reverse("friend_calendar", args=["mochi"]))
        link.refresh_from_db()
        self.assertEqual(link.viewer, self.friend)
        self.assertEqual(link.status, FriendLink.ACCEPTED)

    def test_get_does_not_accept(self):
        link = FriendLink.objects.create(owner=self.owner)
        self.login(self.friend)
        self.client.get(reverse("invite_accept", args=[link.invite_token]))
        link.refresh_from_db()
        self.assertEqual(link.status, FriendLink.PENDING)

    def test_cannot_accept_own_invite(self):
        link = FriendLink.objects.create(owner=self.owner)
        self.login(self.owner)
        resp = self.client.post(reverse("invite_accept", args=[link.invite_token]))
        self.assertRedirects(resp, reverse("friends"))
        link.refresh_from_db()
        self.assertEqual(link.status, FriendLink.PENDING)

    def test_invite_is_single_use(self):
        link = FriendLink.objects.create(owner=self.owner)
        link.accept(self.friend)
        self.login(self.stranger)
        resp = self.client.post(reverse("invite_accept", args=[link.invite_token]))
        self.assertEqual(resp.status_code, 410)
        link.refresh_from_db()
        self.assertEqual(link.viewer, self.friend)

    def test_expired_invite_rejected(self):
        link = FriendLink.objects.create(owner=self.owner)
        FriendLink.objects.filter(pk=link.pk).update(
            created_at=timezone.now() - timedelta(days=FriendLink.INVITE_VALID_DAYS + 1)
        )
        self.login(self.friend)
        resp = self.client.post(reverse("invite_accept", args=[link.invite_token]))
        self.assertEqual(resp.status_code, 410)
        link.refresh_from_db()
        self.assertEqual(link.status, FriendLink.PENDING)
        self.assertIsNone(link.viewer)

    def test_unknown_token_404(self):
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("invite_accept", args=["nope"])).status_code, 404)

    def test_logged_out_invite_goes_to_login_with_next(self):
        link = FriendLink.objects.create(owner=self.owner)
        url = reverse("invite_accept", args=[link.invite_token])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)
        self.assertIn("next=", resp.url)

    def test_signup_with_next_returns_to_invite(self):
        link = FriendLink.objects.create(owner=self.owner)
        invite_url = reverse("invite_accept", args=[link.invite_token])
        resp = self.client.post(
            f"{reverse('signup')}?next={invite_url}",
            {
                "username": "newbie",
                "email": "n@example.com",
                "password1": "a-Strong-pass-123",
                "password2": "a-Strong-pass-123",
            },
        )
        self.assertRedirects(resp, invite_url)

    def test_signup_ignores_external_next(self):
        resp = self.client.post(
            f"{reverse('signup')}?next=https://evil.example.com/",
            {
                "username": "newbie",
                "email": "n@example.com",
                "password1": "a-Strong-pass-123",
                "password2": "a-Strong-pass-123",
            },
        )
        self.assertRedirects(resp, reverse("dashboard"))


class FriendAccessTests(Base):
    def setUp(self):
        super().setUp()
        self.public = entry(self.owner, self.today, summary="Public day")
        self.private = entry(
            self.owner, self.today - timedelta(days=1), summary="Secret day", is_private=True
        )

    def test_friend_can_view_calendar_and_public_entry(self):
        self.link()
        self.login(self.friend)
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.public.date]))
        self.assertContains(resp, "Public day")

    def test_private_entry_hidden_from_friend(self):
        self.link()
        self.login(self.friend)
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.private.date]))
        self.assertEqual(resp.status_code, 404)

    def test_private_entry_not_counted_in_friend_calendar(self):
        self.link()
        self.login(self.friend)
        # Look at the month of the private entry
        month = self.private.date.strftime("%Y-%m")
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]) + f"?month={month}")
        for week in resp.context["weeks"]:
            for cell in week:
                if cell["date"] == self.private.date:
                    self.assertIsNone(cell["entry"])

    def test_owner_still_sees_private_entry(self):
        self.login(self.owner)
        resp = self.client.get(reverse("entry_detail", args=[self.private.date]))
        self.assertContains(resp, "Secret day")

    def test_stranger_gets_404(self):
        self.link()
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["mochi"])).status_code, 404)
        resp = self.client.get(reverse("friend_entry_detail", args=["mochi", self.public.date]))
        self.assertEqual(resp.status_code, 404)

    def test_pending_invite_gives_no_access(self):
        FriendLink.objects.create(owner=self.owner)
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["mochi"])).status_code, 404)

    def test_access_is_one_way(self):
        self.link()  # mochi shares with friend, NOT the other way
        entry(self.friend, self.today, summary="Friend's private life")
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["friend"])).status_code, 404)

    def test_unknown_username_404(self):
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["ghost"])).status_code, 404)

    def test_friend_view_is_read_only(self):
        self.link()
        self.login(self.friend)
        url = reverse("friend_entry_detail", args=["mochi", self.public.date])
        self.assertEqual(self.client.post(url, {"summary": "hacked"}).status_code, 405)
        # and the normal edit/delete routes are scoped to the friend's OWN entries
        self.assertEqual(self.client.get(reverse("entry_edit", args=[self.public.date])).status_code, 404)
        self.assertEqual(self.client.post(reverse("entry_delete", args=[self.public.date])).status_code, 404)
        self.public.refresh_from_db()
        self.assertEqual(self.public.summary, "Public day")

    def test_logged_out_redirected(self):
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)

    def test_owner_cannot_use_friend_url_for_self(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["mochi"])).status_code, 404)


class RemoveAccessTests(Base):
    def test_owner_removes_viewer(self):
        link = self.link()
        entry(self.owner)
        self.login(self.owner)
        resp = self.client.post(reverse("link_remove", args=[link.pk]))
        self.assertRedirects(resp, reverse("friends"))
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["mochi"])).status_code, 404)

    def test_viewer_can_stop_following(self):
        link = self.link()
        self.login(self.friend)
        self.client.post(reverse("link_remove", args=[link.pk]))
        self.assertFalse(FriendLink.objects.filter(pk=link.pk).exists())

    def test_stranger_cannot_remove_link(self):
        link = self.link()
        self.login(self.stranger)
        self.client.post(reverse("link_remove", args=[link.pk]))
        self.assertTrue(FriendLink.objects.filter(pk=link.pk).exists())

    def test_remove_requires_post(self):
        link = self.link()
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("link_remove", args=[link.pk])).status_code, 405)

    def test_owner_cancels_pending_invite(self):
        link = FriendLink.objects.create(owner=self.owner)
        self.login(self.owner)
        self.client.post(reverse("link_remove", args=[link.pk]))
        self.assertFalse(FriendLink.objects.filter(pk=link.pk).exists())

    def test_friends_page_lists_everything(self):
        self.link()
        FriendLink.objects.create(owner=self.owner)
        self.login(self.owner)
        resp = self.client.get(reverse("friends"))
        self.assertContains(resp, "friend")
        self.assertEqual(len(resp.context["invites"]), 1)
        self.assertEqual(resp.context["viewers"].count(), 1)


class CalendarTests(Base):
    def test_own_calendar_shows_entries(self):
        entry(self.owner, self.today, study_hours=2)
        self.login(self.owner)
        resp = self.client.get(reverse("calendar"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["logged_count"], 1)

    def test_calendar_only_shows_own_entries(self):
        entry(self.friend, self.today)
        self.login(self.owner)
        resp = self.client.get(reverse("calendar"))
        self.assertEqual(resp.context["logged_count"], 0)

    def test_month_navigation(self):
        self.login(self.owner)
        resp = self.client.get(reverse("calendar") + "?month=2026-02")
        self.assertEqual(resp.context["month_start"].month, 2)
        self.assertEqual(resp.context["prev"], "2026-01")
        self.assertEqual(resp.context["next"], "2026-03")

    def test_cannot_navigate_into_future(self):
        self.login(self.owner)
        resp = self.client.get(reverse("calendar"))
        self.assertIsNone(resp.context["next"])

    def test_bad_month_falls_back_to_current(self):
        self.login(self.owner)
        for bad in ["abc", "2026-13", "0000-01", "9999-01", "2026", ""]:
            resp = self.client.get(reverse("calendar") + f"?month={bad}")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.context["month_start"].month, self.today.month)

    def test_grid_is_full_weeks_starting_monday(self):
        self.login(self.owner)
        resp = self.client.get(reverse("calendar") + "?month=2026-11")
        for week in resp.context["weeks"]:
            self.assertEqual(len(week), 7)
            self.assertEqual(week[0]["date"].weekday(), 0)

    def test_calendar_requires_login(self):
        self.assertEqual(self.client.get(reverse("calendar")).status_code, 302)

    def test_add_past_day_prefills_date(self):
        self.login(self.owner)
        day = self.today - timedelta(days=3)
        resp = self.client.get(reverse("entry_create") + f"?date={day.isoformat()}")
        self.assertEqual(resp.context["form"].initial["date"], day)

    def test_add_day_ignores_future_date_param(self):
        self.login(self.owner)
        day = self.today + timedelta(days=3)
        resp = self.client.get(reverse("entry_create") + f"?date={day.isoformat()}")
        self.assertEqual(resp.context["form"].initial["date"], self.today)

    def test_parse_month_helper(self):
        self.assertEqual(parse_month("2026-11", self.today), (2026, 11))
        self.assertEqual(parse_month(None, self.today), (self.today.year, self.today.month))
