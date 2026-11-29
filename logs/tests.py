from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import DailyEntry
from .utils import get_current_streak

User = get_user_model()


def make_entry(user, date=None, **kwargs):
    return DailyEntry.objects.create(
        user=user, date=date or timezone.localdate(), summary=kwargs.pop("summary", "Did stuff"), **kwargs
    )


class AuthTests(TestCase):
    def test_signup_logs_user_in_and_redirects(self):
        resp = self.client.post(
            reverse("signup"),
            {
                "username": "mochi",
                "email": "mochi@example.com",
                "password1": "a-Strong-pass-123",
                "password2": "a-Strong-pass-123",
            },
        )
        self.assertRedirects(resp, reverse("dashboard"))
        self.assertTrue(User.objects.filter(username="mochi").exists())

    def test_logged_out_user_is_redirected_to_login(self):
        for name in ["dashboard", "entry_list", "entry_create"]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse("login"), resp.url)


class EntryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("mochi", "m@example.com", "pass12345")
        self.client.login(username="mochi", password="pass12345")

    def test_dashboard_creates_todays_entry(self):
        resp = self.client.post(
            reverse("dashboard"),
            {"summary": "Built DayLog", "study_hours": "3.5", "mood": "good", "notes": ""},
        )
        self.assertRedirects(resp, reverse("dashboard"))
        entry = DailyEntry.objects.get(user=self.user)
        self.assertEqual(entry.date, timezone.localdate())
        self.assertEqual(float(entry.study_hours), 3.5)

    def test_dashboard_post_twice_updates_instead_of_duplicating(self):
        data = {"summary": "First", "study_hours": "1", "mood": "okay", "notes": ""}
        self.client.post(reverse("dashboard"), data)
        data["summary"] = "Second"
        self.client.post(reverse("dashboard"), data)
        self.assertEqual(DailyEntry.objects.filter(user=self.user).count(), 1)
        self.assertEqual(DailyEntry.objects.get(user=self.user).summary, "Second")

    def test_duplicate_date_rejected_in_form(self):
        day = timezone.localdate() - timedelta(days=2)
        make_entry(self.user, day)
        resp = self.client.post(
            reverse("entry_create"),
            {"date": day.isoformat(), "summary": "Again", "study_hours": "1", "mood": "okay", "notes": ""},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(DailyEntry.objects.filter(user=self.user).count(), 1)
        self.assertContains(resp, "already have an entry")

    def test_future_date_rejected(self):
        future = timezone.localdate() + timedelta(days=1)
        resp = self.client.post(
            reverse("entry_create"),
            {"date": future.isoformat(), "summary": "Nope", "study_hours": "1", "mood": "okay", "notes": ""},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(DailyEntry.objects.count(), 0)
        self.assertContains(resp, "hasn&#x27;t happened yet")

    def test_study_hours_above_24_rejected(self):
        resp = self.client.post(
            reverse("dashboard"),
            {"summary": "Too much", "study_hours": "25", "mood": "okay", "notes": ""},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(DailyEntry.objects.count(), 0)

    def test_edit_entry(self):
        entry = make_entry(self.user)
        resp = self.client.post(
            reverse("entry_edit", args=[entry.date]),
            {"date": entry.date.isoformat(), "summary": "Edited", "study_hours": "2", "mood": "great", "notes": ""},
        )
        self.assertRedirects(resp, reverse("entry_detail", args=[entry.date]))
        entry.refresh_from_db()
        self.assertEqual(entry.summary, "Edited")

    def test_delete_entry(self):
        entry = make_entry(self.user)
        resp = self.client.post(reverse("entry_delete", args=[entry.date]))
        self.assertRedirects(resp, reverse("entry_list"))
        self.assertFalse(DailyEntry.objects.exists())

    def test_invalid_date_in_url_is_404(self):
        resp = self.client.get("/entries/2026-02-31/")
        self.assertEqual(resp.status_code, 404)


class PermissionTests(TestCase):
    """User A must never see or change User B's entries."""

    def setUp(self):
        self.a = User.objects.create_user("a", "a@example.com", "pass12345")
        self.b = User.objects.create_user("b", "b@example.com", "pass12345")
        self.entry_b = make_entry(self.b, summary="B's secret day")
        self.client.login(username="a", password="pass12345")
        self.date = self.entry_b.date

    def test_cannot_view_other_users_entry(self):
        resp = self.client.get(reverse("entry_detail", args=[self.date]))
        self.assertEqual(resp.status_code, 404)

    def test_cannot_edit_other_users_entry(self):
        url = reverse("entry_edit", args=[self.date])
        self.assertEqual(self.client.get(url).status_code, 404)
        resp = self.client.post(
            url, {"date": self.date.isoformat(), "summary": "Hacked", "study_hours": "1", "mood": "okay", "notes": ""}
        )
        self.assertEqual(resp.status_code, 404)
        self.entry_b.refresh_from_db()
        self.assertEqual(self.entry_b.summary, "B's secret day")

    def test_cannot_delete_other_users_entry(self):
        resp = self.client.post(reverse("entry_delete", args=[self.date]))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(DailyEntry.objects.filter(pk=self.entry_b.pk).exists())

    def test_list_only_shows_own_entries(self):
        make_entry(self.a, summary="A's day")
        resp = self.client.get(reverse("entry_list"))
        self.assertContains(resp, "A&#x27;s day")
        self.assertNotContains(resp, "B&#x27;s secret day")

    def test_both_users_can_have_entry_for_same_date(self):
        make_entry(self.a, self.date)
        self.assertEqual(DailyEntry.objects.filter(date=self.date).count(), 2)


class StreakTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("mochi", "m@example.com", "pass12345")
        self.today = timezone.localdate()

    def test_no_entries_is_zero(self):
        self.assertEqual(get_current_streak(self.user), 0)

    def test_counts_consecutive_days_ending_today(self):
        for i in range(3):
            make_entry(self.user, self.today - timedelta(days=i))
        self.assertEqual(get_current_streak(self.user), 3)

    def test_streak_survives_if_today_not_logged_yet(self):
        for i in (1, 2):
            make_entry(self.user, self.today - timedelta(days=i))
        self.assertEqual(get_current_streak(self.user), 2)

    def test_gap_breaks_streak(self):
        make_entry(self.user, self.today)
        make_entry(self.user, self.today - timedelta(days=2))
        self.assertEqual(get_current_streak(self.user), 1)
