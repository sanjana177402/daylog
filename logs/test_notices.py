from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import ActivityEvent, DailyEntry, FriendLink

User = get_user_model()


def entry(user, date=None, **kw):
    return DailyEntry.objects.create(
        user=user, date=date or timezone.localdate(), summary=kw.pop("summary", "A day"), **kw
    )


class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("mochi", "mochi@example.com", "pass12345")
        self.friend = User.objects.create_user("friend", "friend@example.com", "pass12345")
        self.stranger = User.objects.create_user("stranger", "s@example.com", "pass12345")
        self.today = timezone.localdate()
        self.yesterday = self.today - timedelta(days=1)

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password="pass12345")

    def link(self, **kw):
        link = FriendLink.objects.create(owner=self.owner, **kw)
        link.accept(self.friend)
        return link

    def form(self, date, **over):
        data = {"date": date.isoformat(), "summary": "A day", "study_hours": "1", "mood": "okay", "notes": ""}
        data.update(over)
        return data


class EventCreationTests(Base):
    def setUp(self):
        super().setUp()
        self.login(self.owner)

    def test_deleting_public_entry_creates_event(self):
        e = entry(self.owner, self.yesterday)
        self.client.post(reverse("entry_delete", args=[e.date]))
        ev = ActivityEvent.objects.get()
        self.assertEqual((ev.owner, ev.kind, ev.entry_date), (self.owner, "deleted", self.yesterday))

    def test_deleting_private_entry_creates_no_event(self):
        e = entry(self.owner, self.yesterday, is_private=True)
        self.client.post(reverse("entry_delete", args=[e.date]))
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_get_on_delete_page_does_not_delete_or_log(self):
        e = entry(self.owner, self.yesterday)
        self.client.get(reverse("entry_delete", args=[e.date]))
        self.assertTrue(DailyEntry.objects.filter(pk=e.pk).exists())
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_making_public_entry_private_creates_hidden_event(self):
        e = entry(self.owner, self.yesterday)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(e.date, is_private="on"))
        ev = ActivityEvent.objects.get()
        self.assertEqual((ev.kind, ev.entry_date), ("hidden", self.yesterday))

    def test_plain_edit_creates_no_event(self):
        e = entry(self.owner, self.yesterday)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(e.date, summary="Changed"))
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_private_stays_private_creates_no_event(self):
        e = entry(self.owner, self.yesterday, is_private=True)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(e.date, is_private="on"))
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_making_private_entry_public_creates_no_event(self):
        e = entry(self.owner, self.yesterday, is_private=True)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(e.date))
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_moving_public_entry_to_new_date_logs_deletion_of_old_date(self):
        e = entry(self.owner, self.yesterday)
        new_date = self.today - timedelta(days=5)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(new_date))
        ev = ActivityEvent.objects.get()
        self.assertEqual((ev.kind, ev.entry_date), ("deleted", self.yesterday))

    def test_moving_and_hiding_logs_hidden_for_old_date(self):
        e = entry(self.owner, self.yesterday)
        new_date = self.today - timedelta(days=5)
        self.client.post(reverse("entry_edit", args=[e.date]), self.form(new_date, is_private="on"))
        ev = ActivityEvent.objects.get()
        self.assertEqual((ev.kind, ev.entry_date), ("hidden", self.yesterday))

    def test_dashboard_hiding_todays_public_entry_creates_event(self):
        entry(self.owner, self.today)
        data = {"summary": "A day", "study_hours": "1", "mood": "okay", "notes": "", "is_private": "on"}
        self.client.post(reverse("dashboard"), data)
        ev = ActivityEvent.objects.get()
        self.assertEqual((ev.kind, ev.entry_date), ("hidden", self.today))

    def test_dashboard_first_save_as_private_creates_no_event(self):
        data = {"summary": "A day", "study_hours": "1", "mood": "okay", "notes": "", "is_private": "on"}
        self.client.post(reverse("dashboard"), data)
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_dashboard_normal_update_creates_no_event(self):
        entry(self.owner, self.today)
        data = {"summary": "Changed", "study_hours": "2", "mood": "good", "notes": ""}
        self.client.post(reverse("dashboard"), data)
        self.assertEqual(ActivityEvent.objects.count(), 0)


class FriendSeesActivityTests(Base):
    def test_friend_sees_deleted_marker_and_activity(self):
        self.link()
        e = entry(self.owner, self.yesterday)
        self.login(self.owner)
        self.client.post(reverse("entry_delete", args=[e.date]))

        self.login(self.friend)
        month = self.yesterday.strftime("%Y-%m")
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]) + f"?month={month}")
        cells = {c["date"]: c for w in resp.context["weeks"] for c in w}
        self.assertIsNotNone(cells[self.yesterday]["notice"])
        self.assertIsNone(cells[self.yesterday]["entry"])
        self.assertContains(resp, "deleted the entry for")
        self.assertEqual(len(resp.context["activity"]), 1)

    def test_notice_clears_when_day_is_logged_again(self):
        self.link()
        e = entry(self.owner, self.yesterday)
        self.login(self.owner)
        self.client.post(reverse("entry_delete", args=[e.date]))
        entry(self.owner, self.yesterday, summary="Back again")

        self.login(self.friend)
        month = self.yesterday.strftime("%Y-%m")
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]) + f"?month={month}")
        cells = {c["date"]: c for w in resp.context["weeks"] for c in w}
        self.assertIsNotNone(cells[self.yesterday]["entry"])
        self.assertIsNone(cells[self.yesterday]["notice"])

    def test_events_before_friend_joined_are_not_shown(self):
        ActivityEvent.objects.create(owner=self.owner, kind="deleted", entry_date=self.yesterday)
        self.link()  # accepted AFTER the event
        self.login(self.friend)
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]))
        self.assertEqual(len(resp.context["activity"]), 0)

    def test_stranger_cannot_see_activity(self):
        self.link()
        ActivityEvent.objects.create(owner=self.owner, kind="deleted", entry_date=self.yesterday)
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("friend_calendar", args=["mochi"])).status_code, 404)

    def test_private_deletion_leaves_no_trace_for_friend(self):
        self.link()
        e = entry(self.owner, self.yesterday, is_private=True)
        self.login(self.owner)
        self.client.post(reverse("entry_delete", args=[e.date]))
        self.login(self.friend)
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]))
        self.assertEqual(len(resp.context["activity"]), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_owner_own_calendar_has_no_activity_panel(self):
        self.login(self.owner)
        resp = self.client.get(reverse("calendar"))
        self.assertNotContains(resp, "Recent activity")


class EmailTests(Base):
    def delete_public_entry(self):
        e = entry(self.owner, self.yesterday)
        self.login(self.owner)
        return self.client.post(reverse("entry_delete", args=[e.date]))

    def test_viewer_gets_email_on_delete(self):
        self.link()
        self.delete_public_entry()
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["friend@example.com"])
        self.assertIn("mochi", msg.subject)
        self.assertIn("deleted the entry for", msg.subject)
        self.assertIn(reverse("friend_calendar", args=["mochi"]), msg.body)

    def test_viewer_gets_email_on_hide(self):
        self.link()
        e = entry(self.owner, self.yesterday)
        self.login(self.owner)
        self.client.post(reverse("entry_edit", args=[e.date]), {
            "date": e.date.isoformat(), "summary": "A day", "study_hours": "1",
            "mood": "okay", "notes": "", "is_private": "on"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("hid the entry for", mail.outbox[0].subject)

    def test_owner_is_not_emailed(self):
        self.link()
        self.delete_public_entry()
        self.assertNotIn("mochi@example.com", [a for m in mail.outbox for a in m.to])

    def test_no_viewers_no_email(self):
        self.delete_public_entry()
        self.assertEqual(len(mail.outbox), 0)

    def test_pending_invite_gets_no_email(self):
        FriendLink.objects.create(owner=self.owner)
        self.delete_public_entry()
        self.assertEqual(len(mail.outbox), 0)

    def test_email_off_means_no_email_but_activity_still_visible(self):
        link = self.link()
        link.notify_by_email = False
        link.save()
        self.delete_public_entry()
        self.assertEqual(len(mail.outbox), 0)
        self.login(self.friend)
        resp = self.client.get(reverse("friend_calendar", args=["mochi"]))
        self.assertEqual(len(resp.context["activity"]), 1)

    def test_viewer_without_email_address_is_skipped(self):
        self.friend.email = ""
        self.friend.save()
        self.link()
        self.delete_public_entry()
        self.assertEqual(len(mail.outbox), 0)

    def test_two_viewers_each_get_one_email(self):
        self.link()
        other = User.objects.create_user("other", "other@example.com", "pass12345")
        FriendLink.objects.create(owner=self.owner).accept(other)
        self.delete_public_entry()
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["friend@example.com", "other@example.com"])

    def test_email_failure_does_not_break_delete(self):
        self.link()
        e = entry(self.owner, self.yesterday)
        self.login(self.owner)
        with mock.patch("logs.notifications.send_mail", side_effect=Exception("smtp down")):
            resp = self.client.post(reverse("entry_delete", args=[e.date]))
        self.assertRedirects(resp, reverse("entry_list"))
        self.assertFalse(DailyEntry.objects.filter(pk=e.pk).exists())
        self.assertEqual(ActivityEvent.objects.count(), 1)


class ToggleEmailTests(Base):
    def test_viewer_can_toggle(self):
        link = self.link()
        self.login(self.friend)
        resp = self.client.post(reverse("link_toggle_email", args=[link.pk]))
        self.assertRedirects(resp, reverse("friends"))
        link.refresh_from_db()
        self.assertFalse(link.notify_by_email)
        self.client.post(reverse("link_toggle_email", args=[link.pk]))
        link.refresh_from_db()
        self.assertTrue(link.notify_by_email)

    def test_owner_cannot_toggle_viewers_setting(self):
        link = self.link()
        self.login(self.owner)
        self.assertEqual(self.client.post(reverse("link_toggle_email", args=[link.pk])).status_code, 404)
        link.refresh_from_db()
        self.assertTrue(link.notify_by_email)

    def test_stranger_cannot_toggle(self):
        link = self.link()
        self.login(self.stranger)
        self.assertEqual(self.client.post(reverse("link_toggle_email", args=[link.pk])).status_code, 404)

    def test_toggle_requires_post(self):
        link = self.link()
        self.login(self.friend)
        self.assertEqual(self.client.get(reverse("link_toggle_email", args=[link.pk])).status_code, 405)

    def test_friends_page_shows_toggle(self):
        self.link()
        self.login(self.friend)
        self.assertContains(self.client.get(reverse("friends")), "Email alerts: On")


class ErrorPageTests(Base):
    def test_custom_404(self):
        self.login(self.owner)
        resp = self.client.get("/definitely-not-a-page/")
        self.assertContains(resp, "find that page", status_code=404)
