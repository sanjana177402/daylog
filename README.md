# DayLog

> **Small days, big proof.**

A Django web app for logging what you did each day. Weeks 1-2 cover sign-up and login, daily entries, a streak counter, a month calendar, and friend sharing via invite links (read-only, private days hidden).

## Run it locally

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # Windows: copy .env.example .env
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```

Open http://127.0.0.1:8000

## Run the tests

```bash
python manage.py test
```

## Features
- Sign up, log in, log out
- One entry per day: summary, study hours, mood, notes, private flag
- Dashboard with today's form, streak and recent days
- Add a past day, edit or delete any day
- Month calendar for your own log, with one-click "add this day"
- Friend invites: single-use links that expire after 7 days
- Friends get a read-only view of your calendar and days; days marked private never show
- Stats page (own, and a friend's public days): streaks, 30-day and 8-week charts, best weekday, moods
- Comments on a day: friends see their own comments and the owner's replies; email alerts both ways
- Soft pastel theme with a light / night toggle (remembered in the browser)
- Either side can end the sharing at any time
- If you delete a day (or hide one your friend could see), your friend sees a marker on the calendar, an entry in "Recent activity", and gets an email (they can switch emails off)
- Every query is scoped to the logged-in user or an accepted friend link (tested)

## Project layout
```
config/     settings, root URLs
accounts/   sign-up form and view, login/logout URLs
logs/       DailyEntry model, forms, views, streak helper, tests
templates/  base layout + pages
static/     CSS
```

## Deploy (Render + external Postgres + Brevo email)

Render's free Postgres expires after 30 days and its free web services block SMTP, so:

1. Push this repo to GitHub.
2. Create a free PostgreSQL database on an external provider (for example Neon or Supabase) and copy its connection URL.
3. Create a free Brevo account, verify your sender email, and create an API key.
4. On Render: New > Blueprint > choose the repo (it reads `render.yaml`).
5. Set the environment variables when asked:
   - `DATABASE_URL` = the Postgres URL from step 2
   - `BREVO_API_KEY` = the key from step 3
   - `DEFAULT_FROM_EMAIL` = `DayLog <your-verified-sender@example.com>`
6. After the first deploy, open the Render shell and run `python manage.py createsuperuser` (optional, for /admin/).
7. Test sign-up, an entry, an invite and a delete notice on the live URL.

Free Render web services sleep after about 15 idle minutes, so the first visit can take up to a minute.

## Roadmap
- Next: password reset by email, AI weekly recap
