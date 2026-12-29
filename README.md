# LeadTrack

A simple lead tracker for local home-service companies (HVAC, plumbing, roofing, electrical, remodeling…).
It makes sure no customer inquiry gets forgotten: every lead has a status, a follow-up date and a full activity history.

Runs entirely on your own PC. No accounts, no paid services, no internet needed after setup.

![The dashboard with demo leads](docs/dashboard.png)

## Quick start (Windows)

1. Install **Python 3.10 or newer** from <https://www.python.org/downloads/> (tick **"Add python.exe to PATH"**).
2. Double-click **`start.bat`**.

The first run creates a private virtual environment, installs Flask, creates the database, loads demo data,
and opens <http://127.0.0.1:5000> in your browser. Close the window to stop the app.

Other options:

| Task | How |
|---|---|
| Use another port | `set PORT=8080` then `start.bat` |
| Reset to fresh demo data | `.venv\Scripts\python seed.py --reset` |
| Start with an empty database (no demo data) | delete the `data` folder, `set LEADTRACK_NO_DEMO=1`, then `start.bat` |
| Run the tests | double-click `run_tests.bat` |
| Back up your data | copy `data\leadtrack.db` |
| Use a different DB file | set `LEADTRACK_DB=C:\path\to\file.db` |

## Features

- **Dashboard** – total / new / contacted / quote sent / won / lost / follow-up due, follow-ups due, recent activity
- **Leads** – create, edit, delete; search; filter by status, service, follow-up; sort by newest or highest value
- **Lead page** – customer + job info, status, notes, follow-up date, value, activity history
- **Activity log** – phone call, email, text, estimate, appointment, note (status changes are logged automatically)
- **Follow-ups** – everything due today or overdue, with one-click snooze (tomorrow / +3 days / +1 week) and "mark done"
- **Reports** – total leads, conversion rate, pipeline value, won revenue, lost opportunities, breakdown by source and service
- **CSV export** – all leads, or whatever the current list filters show (opens cleanly in Excel)
- **Customer request form** – public page at `/request`; submissions become New leads due for follow-up today (spam honeypot included)
- **CSV import** – bring in an existing spreadsheet (flexible column names, bad rows reported); template download
- **Settings** – set the business name shown in the app and on the request form
- **Demo data** – 21 realistic leads with activity history, dated relative to today

## Project layout

```
app.py              Flask routes, template filters, CSV export, entry point
db.py               SQLite schema + all queries (no ORM)
seed.py             Demo data (python seed.py [--reset])
templates/          Jinja2 pages (base, dashboard, leads, lead_detail, lead_form, followups, reports)
static/             style.css, theme.css (dark mode), app.js (no build step, no frameworks)
tests/test_app.py   pytest suite
start.bat           One-click launcher      run_tests.bat   One-click test runner
data/leadtrack.db   Created on first run (git-ignored)
```

Stack: Python + Flask + SQLite. Chosen because they are already common on Windows, need nothing paid,
and the single `.db` file is trivial to back up and move to a small server later.

## Notes & limitations

- Single user, no login. Anyone who can reach the URL can see and edit everything.
  The server binds to `127.0.0.1` only; set `HOST=0.0.0.0` only on a trusted network, and name the address people type in `LEADTRACK_HOSTS` (several: with spaces between them); any other address is refused.
- The built-in Flask server is for demos. For real deployment use a production server (e.g. `waitress`) and add authentication.
- The request form has no rate limiting beyond a honeypot field
- No email/SMS sending, calendar sync, or file attachments yet (deliberately out of scope for v1).
- Form posts from other websites are refused, except to the public request form. There is still no sign-in.

## Verify the request workflow

Run `.venv\Scripts\python.exe verify_intake.py` from the repository root. It exercises the request form, status endpoint, lead list, and follow-up list using a disposable database. The JSON report contains the observed checks and the synthetic lead status. Exit code 0 means all checks passed.

## Helping

See `CONTRIBUTING.md`. Security problems: `SECURITY.md`. Changes are listed in `CHANGELOG.md`.

## Licence

MIT, see `LICENSE`. Flask is a separate project with its own licence (BSD-3-Clause).
