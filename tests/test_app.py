import csv
import io
import os
import sys
from contextlib import closing
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
import seed  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    return create_app(str(tmp_path / "test.db"))


def test_the_session_key_is_never_a_published_one(tmp_path, monkeypatch):
    monkeypatch.delenv("LEADTRACK_SECRET", raising=False)
    keys = {create_app(str(tmp_path / f"{n}.db")).secret_key for n in "ab"}
    assert len(keys) == 2 and all(len(k) == 32 for k in keys)
    monkeypatch.setenv("LEADTRACK_SECRET", "chosen by the user")
    assert create_app(str(tmp_path / "c.db")).secret_key == "chosen by the user"


def test_starting_leaves_no_open_database(tmp_path):
    """Windows could not delete or replace the file; verify_intake.py crashed at its end."""
    import verify_intake
    assert verify_intake.verify_intake()["ok"]
    create_app(str(tmp_path / "x.db"))
    os.replace(tmp_path / "x.db", tmp_path / "y.db")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seeded(app):
    with db.connect(app.config["DB_PATH"]) as conn:
        seed.seed(conn)
    return app.test_client()


def new_lead(client, **over):
    data = {"name": "Test Customer", "phone": "555-0100", "email": "t@example.com", "address": "1 Main St",
            "service": "HVAC", "description": "No heat", "source": "Google", "value": "1,500",
            "status": "New", "follow_up": "", "notes": "n"}
    data.update(over)
    return client.post("/leads/new", data=data, follow_redirects=False)


def lead_id_from(resp):
    return int(resp.headers["Location"].rstrip("/").split("/")[-1])


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


# ---------- pages render ----------
def test_status_checks_the_configured_lead_store(client, app, tmp_path):
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.get_json() == {"service": "leadtrack", "ready": True}

    absent = tmp_path / "absent.db"
    app.config["DB_PATH"] = str(absent)
    response = client.get("/api/status")
    assert response.status_code == 503
    assert response.get_json() == {"service": "leadtrack", "ready": False}
    assert not absent.exists()


def test_status_requires_receipt_store_and_legacy_reopen_preserves_lead(client, app):
    lead_id = lead_id_from(new_lead(client, name="Existing lead"))
    database = app.config["DB_PATH"]
    with closing(db.connect(database)) as conn, conn:
        conn.execute("DROP TABLE website_requests")

    assert client.get("/api/status").status_code == 503
    with closing(db.connect(database)) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='website_requests'").fetchone() is None

    reopened = create_app(database).test_client()
    assert reopened.get("/api/status").get_json() == {"service": "leadtrack", "ready": True}
    assert b"Existing lead" in reopened.get(f"/leads/{lead_id}").data


def test_empty_state_pages(client):
    for url in ("/", "/leads", "/followups", "/reports"):
        r = client.get(url)
        assert r.status_code == 200, url
    assert b"No leads yet" in client.get("/leads").data
    assert b"all caught up" in client.get("/followups").data


def test_seeded_pages_render(seeded):
    for url in ("/", "/leads", "/followups", "/reports", "/leads/1", "/leads/1/edit", "/leads/new"):
        assert seeded.get(url).status_code == 200, url


def test_404(client):
    assert client.get("/leads/999").status_code == 404


# ---------- create / validate ----------
def test_create_lead_and_detail(client):
    r = new_lead(client, name="Jane <b>Smith</b>")
    assert r.status_code == 302
    page = client.get(r.headers["Location"]).data.decode()
    assert "&lt;b&gt;Smith&lt;/b&gt;" in page  # escaped
    assert "$1,500" in page
    assert "Lead created" in page  # activity history entry


def test_validation_errors(client):
    r = new_lead(client, name="", value="abc", email="nope", follow_up="31-31-31", status="Bogus")
    assert r.status_code == 400
    body = r.data.decode()
    for msg in ("Customer name is required", "valid dollar amount", "valid email", "valid date", "valid status"):
        assert msg in body
    assert client.get("/leads").data.count(b"Test Customer") == 0


def test_edit_and_status_activity(client):
    lid = lead_id_from(new_lead(client))
    r = client.post(f"/leads/{lid}/edit", data={"name": "Renamed", "status": "Won", "value": "999",
                                                "service": "HVAC", "source": "Google"})
    assert r.status_code == 302
    page = client.get(f"/leads/{lid}").data.decode()
    assert "Renamed" in page and "New → Won" in page


def test_delete_lead(client):
    lid = lead_id_from(new_lead(client))
    assert client.post(f"/leads/{lid}/delete").status_code == 302
    assert client.get(f"/leads/{lid}").status_code == 404


# ---------- activity ----------
def test_log_activity_types(client):
    lid = lead_id_from(new_lead(client))
    for t in db.ACTIVITY_TYPES:
        client.post(f"/leads/{lid}/activity", data={"type": t, "note": f"did {t}"})
    page = client.get(f"/leads/{lid}").data.decode()
    for t in db.ACTIVITY_TYPES:
        assert f"did {t}" in page


def test_activity_validation(client):
    lid = lead_id_from(new_lead(client))
    assert client.post(f"/leads/{lid}/activity", data={"type": "Hack", "note": "x"}).status_code == 400
    client.post(f"/leads/{lid}/activity", data={"type": "Note", "note": "  "})
    with db.connect(client.application.config["DB_PATH"]) as conn:
        assert len(db.get_activities(conn, lid)) == 1  # only "Created"
    assert client.post("/leads/999/activity", data={"type": "Note", "note": "x"}).status_code == 404


# ---------- list: search / filter / sort ----------
def test_search_filter_sort(client):
    new_lead(client, name="Alpha Roofing Co", service="Roofing", status="Won", value="9000")
    new_lead(client, name="Bravo Plumbing", service="Plumbing", status="New", value="100")
    new_lead(client, name="Charlie HVAC", service="HVAC", status="New", value="5000", phone="777-1234")

    def names(qs):
        html = client.get("/leads?" + qs).data.decode()
        return [n for n in ("Alpha Roofing Co", "Bravo Plumbing", "Charlie HVAC") if n in html], html

    assert names("q=bravo")[0] == ["Bravo Plumbing"]
    assert names("q=777-1234")[0] == ["Charlie HVAC"]
    assert names("status=New")[0] == ["Bravo Plumbing", "Charlie HVAC"]
    assert names("service=Roofing")[0] == ["Alpha Roofing Co"]
    html = names("sort=value")[1]
    assert html.index("Alpha Roofing") < html.index("Charlie HVAC") < html.index("Bravo Plumbing")
    html = names("sort=newest")[1]  # newest = highest id first
    assert html.index("Charlie HVAC") < html.index("Bravo Plumbing") < html.index("Alpha Roofing")
    assert b"No leads match" in client.get("/leads?q=zzzzz").data


def test_filter_by_followup(client):
    new_lead(client, name="Overdue Olive", follow_up=day(-3))
    new_lead(client, name="Today Tina", follow_up=day(0))
    new_lead(client, name="Future Fred", follow_up=day(5))
    new_lead(client, name="Nodate Nick")
    new_lead(client, name="Won Wendy", follow_up=day(-1), status="Won")

    def has(qs, name):
        return name in client.get("/leads?" + qs).data.decode()

    assert has("followup=due", "Overdue Olive") and has("followup=due", "Today Tina")
    assert not has("followup=due", "Future Fred") and not has("followup=due", "Won Wendy")
    assert has("followup=overdue", "Overdue Olive") and not has("followup=overdue", "Today Tina")
    assert has("followup=upcoming", "Future Fred") and not has("followup=upcoming", "Today Tina")
    assert has("followup=none", "Nodate Nick") and not has("followup=none", "Future Fred")


# ---------- follow-ups ----------
def test_followups_page_and_snooze(client):
    lid = lead_id_from(new_lead(client, name="Due Dave", follow_up=day(-2)))
    new_lead(client, name="Later Lucy", follow_up=day(10))
    page = client.get("/followups").data.decode()
    due_section = page.split("Coming up")[0]
    assert "Due Dave" in due_section and "Later Lucy" not in due_section
    assert "overdue" in page

    client.post(f"/leads/{lid}/followup", data={"action": "snooze", "days": "3", "next": "/followups"})
    page = client.get("/followups").data.decode()
    assert "Due Dave" not in page.split("Coming up")[0]

    client.post(f"/leads/{lid}/followup", data={"action": "clear"})
    with db.connect(client.application.config["DB_PATH"]) as conn:
        assert db.get_lead(conn, lid)["follow_up"] is None


def test_open_redirect_blocked(client):
    lid = lead_id_from(new_lead(client))
    r = client.post(f"/leads/{lid}/followup", data={"action": "clear", "next": "//evil.com"})
    assert r.headers["Location"] == f"/leads/{lid}"


# ---------- dashboard & reports ----------
def test_dashboard_counts(client):
    new_lead(client, status="New")
    new_lead(client, status="New", follow_up=day(0))
    new_lead(client, status="Contacted")
    new_lead(client, status="Estimate Sent")
    new_lead(client, status="Won")
    new_lead(client, status="Lost", follow_up=day(-5))  # closed leads never count as due
    with db.connect(client.application.config["DB_PATH"]) as conn:
        s = db.dashboard_stats(conn)
    assert s["total"] == 6 and s["due"] == 1
    assert s["counts"]["New"] == 2 and s["counts"]["Won"] == 1 and s["counts"]["Lost"] == 1
    assert client.get("/").status_code == 200


def test_report_math(client):
    new_lead(client, status="Won", value="1000")
    new_lead(client, status="Won", value="3000")
    new_lead(client, status="Lost", value="500")
    new_lead(client, status="New", value="2000")
    new_lead(client, status="Estimate Sent", value="4000")
    with db.connect(client.application.config["DB_PATH"]) as conn:
        r = db.report_stats(conn)
    assert r["total"] == 5
    assert r["conversion"] == 40.0
    assert r["win_rate"] == pytest.approx(66.7, abs=0.05)
    assert r["won_revenue"] == 4000 and r["pipeline"] == 6000
    assert r["lost"] == 1 and r["lost_value"] == 500
    page = client.get("/reports").data.decode()
    assert "40.0%" in page and "$6,000" in page and "$4,000" in page


def test_report_empty_no_division_error(client):
    with db.connect(client.application.config["DB_PATH"]) as conn:
        r = db.report_stats(conn)
    assert r["conversion"] == 0 and r["win_rate"] == 0


def test_won_values_are_not_presented_as_collected_revenue(client):
    new_lead(client, status="Won", value="1250")
    for path in ("/", "/reports"):
        html = client.get(path).data.decode()
        assert "Won job value" in html and "Won revenue" not in html
    assert "recorded lead values" in client.get("/reports").data.decode()


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e999", "-1"])
def test_nonfinite_or_negative_lead_values_are_rejected(client, app, value):
    response = new_lead(client, value=value)
    assert response.status_code == 400 and b"Enter a valid dollar amount" in response.data
    with closing(db.connect(app.config["DB_PATH"])) as conn:
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0


# ---------- CSV ----------
def parse_csv(resp):
    text = resp.data.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def test_csv_export(seeded):
    r = seeded.get("/export.csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv" and "attachment" in r.headers["Content-Disposition"]
    rows = parse_csv(r)
    assert len(rows) == len(seed.LEADS)
    assert {"name", "phone", "status", "value", "follow_up"} <= set(rows[0])


def test_csv_respects_filters_and_escapes(client):
    new_lead(client, name='Smith, "Bob"', status="Won", description="line1\nline2")
    new_lead(client, name="=HYPERLINK(\"http://x\")", status="New")
    won = parse_csv(client.get("/export.csv?status=Won"))
    assert len(won) == 1 and won[0]["name"] == 'Smith, "Bob"' and "line2" in won[0]["description"]
    evil = parse_csv(client.get("/export.csv?status=New"))[0]
    assert evil["name"].startswith("'=")  # formula neutralised


# ---------- seed ----------
def test_seed_is_realistic(seeded):
    with db.connect(seeded.application.config["DB_PATH"]) as conn:
        s = db.dashboard_stats(conn)
        assert s["total"] >= 15 and s["due"] >= 3
        assert all(c > 0 for c in s["counts"].values())
        assert len({r["service"] for r in conn.execute("SELECT service FROM leads")}) >= 5
        assert db.recent_activity(conn)


def test_seed_if_empty_is_idempotent(app):
    with db.connect(app.config["DB_PATH"]) as conn:
        assert seed.seed_if_empty(conn) is True
        assert seed.seed_if_empty(conn) is False
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == len(seed.LEADS)


# ---------- the 2-5 minute demo flow, end to end ----------
def test_demo_flow(seeded):
    c = seeded
    before = c.get("/").data.decode()
    assert "Estimated pipeline" in before and "Won job value" in before and "Est. scheduled" in before
    r = new_lead(c, name="Demo Customer", service="Auto Repair", value="2400", follow_up=day(0))
    lid = lead_id_from(r)
    assert "Demo Customer" in c.get("/followups").data.decode()           # due today shows up
    c.post(f"/leads/{lid}/status", data={"status": "Contacted"})
    c.post(f"/leads/{lid}/activity", data={"type": "Phone call", "note": "Spoke with customer"})
    c.post(f"/leads/{lid}/followup", data={"action": "set", "date": day(4)})
    assert "Demo Customer" not in c.get("/followups").data.decode().split("Coming up")[0]
    page = c.get(f"/leads/{lid}").data.decode()
    assert "Spoke with customer" in page and "New → Contacted" in page
    c.post(f"/leads/{lid}/status", data={"status": "Won"})
    with db.connect(c.application.config["DB_PATH"]) as conn:
        assert db.dashboard_stats(conn)["won_revenue"] >= 2400


# ---------- customer request form ----------
def test_request_form_creates_due_lead(client):
    assert client.get("/request").status_code == 200
    r = client.post("/request", data={"name": "Web Visitor", "phone": "555-1212", "service": "Plumbing",
                                      "description": "Leak under sink", "status": "Won", "value": "99999"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/request/thanks")
    assert client.get("/request/thanks").status_code == 200
    with db.connect(client.application.config["DB_PATH"]) as conn:
        lead = conn.execute("SELECT * FROM leads WHERE name='Web Visitor'").fetchone()
        assert lead["status"] == "New" and lead["source"] == "Website"  # visitor can't set these
        assert lead["value"] == 0 and lead["follow_up"] == db.today()
        assert db.dashboard_stats(conn)["due"] == 1


def test_request_form_validation_and_honeypot(client):
    r = client.post("/request", data={"name": "No Contact"})
    assert r.status_code == 400 and b"phone number or email" in r.data
    client.post("/request", data={"name": "Bot", "phone": "1", "website": "http://spam"})
    with db.connect(client.application.config["DB_PATH"]) as conn:
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0


def test_form_retry_reuses_the_receipt_after_application_restart(client):
    import re
    from app import create_app

    form = client.get("/request").get_data(as_text=True)
    token = re.search(r'name="submission_id" value="([0-9a-f]{32})"', form)[1]
    body = {"name": "Website retry fixture", "phone": "555-0152", "submission_id": token}
    first = client.post("/request", data=body)
    assert first.status_code == 302 and first.headers["Location"] == f"/request/thanks?receipt={token}"
    db_path = client.application.config["DB_PATH"]
    restarted = create_app(db_path).test_client()
    replay = restarted.post("/request", data=body)
    assert replay.status_code == 302 and replay.headers["Location"] == first.headers["Location"]
    with db.connect(db_path) as conn:
        lead = conn.execute("SELECT id FROM leads").fetchall()
        assert len(lead) == 1
        assert conn.execute("SELECT COUNT(*) FROM activities WHERE type = 'Note'").fetchone()[0] == 1
    assert token.encode() in restarted.get(first.headers["Location"]).data
    assert token.encode() in restarted.get(f"/leads/{lead[0]['id']}").data
    assert restarted.get("/request/thanks?receipt=" + "f" * 32).status_code == 404
    headers = {"Accept": "application/json"}
    receipt = restarted.get(first.headers["Location"], headers=headers)
    assert receipt.get_json() == {"service": "leadtrack", "received": True, "reference": token}
    assert receipt.headers["Cache-Control"] == "no-store" and "Accept" in receipt.headers["Vary"]
    missing = restarted.get("/request/thanks?receipt=" + "f" * 32, headers=headers)
    assert missing.status_code == 404 and missing.get_json()["received"] is False
    conflict = restarted.post("/request", data={**body, "description": "A different request"})
    assert conflict.status_code == 409 and token.encode() not in conflict.data


def test_website_request_rolls_back_when_its_activity_cannot_be_saved(client, monkeypatch):
    import sqlite3

    def fail(*args):
        raise sqlite3.OperationalError("fixture write failed")

    monkeypatch.setattr(db, "add_activity", fail)
    token = "a" * 32
    result = client.post("/request", data={"name": "Failed write", "phone": "555-0152", "submission_id": token})
    assert result.status_code == 503 and token.encode() in result.data and b"Try again" in result.data
    with db.connect(client.application.config["DB_PATH"]) as conn:
        for table in ("leads", "activities", "website_requests"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


# ---------- settings ----------
def test_company_name_setting(client):
    client.post("/settings", data={"company": "Summit Roofing"})
    assert b"Summit Roofing" in client.get("/").data
    assert b"Summit Roofing" in client.get("/request").data
    client.post("/settings", data={"company": "  "})
    assert b"LeadTrack" in client.get("/").data


# ---------- CSV import ----------
def upload(client, text):
    return client.post("/import", data={"file": (io.BytesIO(text.encode("utf-8")), "leads.csv")},
                       content_type="multipart/form-data")


def test_import_csv(client):
    csv_text = ("Customer,Phone Number,Estimate,Service,Status,Follow-up Date\n"
                "Alice A,555-1,\"$1,200\",hvac,Estimate Sent,2030-01-05\n"
                "Bob B,555-2,300,Underwater Basket Weaving,bogus,\n"
                ",555-3,100,HVAC,New,\n"
                "Carl C,555-4,abc,Plumbing,New,\n")
    page = upload(client, csv_text).data.decode()
    assert "2 leads imported, 2 skipped" in page and "Row 4" in page and "Row 5" in page
    with db.connect(client.application.config["DB_PATH"]) as conn:
        a = conn.execute("SELECT * FROM leads WHERE name='Alice A'").fetchone()
        b = conn.execute("SELECT * FROM leads WHERE name='Bob B'").fetchone()
    assert a["value"] == 1200 and a["service"] == "HVAC" and a["status"] == "Estimate Sent" and a["follow_up"] == "2030-01-05"
    assert b["service"] == "Other" and b["status"] == "New"


def test_import_errors_and_template(client):
    assert b"Choose a CSV file" in client.post("/import", data={}, content_type="multipart/form-data").data
    assert b"No customer name column" in upload(client, "foo,bar\n1,2\n").data
    assert b"no data rows" in upload(client, "name,phone\n").data
    t = client.get("/import/template.csv")
    assert t.status_code == 200 and t.data.startswith(b"name,phone")
    # the template itself must be importable
    assert b"1 lead imported" in upload(client, t.data.decode()).data


def test_export_then_import_roundtrip(seeded):
    exported = seeded.get("/export.csv").data.decode("utf-8-sig")
    page = upload(seeded, exported).data.decode()
    assert f"{len(seed.LEADS)} leads imported" in page


def test_another_website_cannot_change_leads(client):
    lead = lead_id_from(new_lead(client))
    for headers in ({"Origin": "http://evil.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}):
        assert client.post(f"/leads/{lead}/delete", headers=headers).status_code == 403
    assert client.get(f"/leads/{lead}").status_code == 200
    assert client.post(f"/leads/{lead}/delete", headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}).status_code == 302
    assert client.get(f"/leads/{lead}").status_code == 404


def test_the_public_request_form_still_takes_posts_from_the_customers_website(client):
    sent = client.post("/request", data={"name": "Ann", "phone": "555-0101", "service": "HVAC"}, headers={"Origin": "https://shop.example"})
    assert sent.status_code == 302 and "/request/thanks" in sent.headers["Location"]


def test_text_typed_as_code_is_shown_as_text(client):
    bad = "<script>alert(1)</script>"
    lead = lead_id_from(new_lead(client, name=bad, notes=bad))
    for page in (f"/leads/{lead}", "/leads", "/"):
        assert bad not in client.get(page).get_data(as_text=True)


def test_a_website_that_points_its_name_at_this_pc_gets_nothing(client, tmp_path, monkeypatch):
    lead = lead_id_from(new_lead(client))
    evil = {"Host": "evil.example:5000", "Origin": "http://evil.example:5000", "Sec-Fetch-Site": "same-origin"}
    for path in ("/leads", "/export.csv", "/api/status", "/request"):
        assert client.get(path, headers=evil).status_code == 400
    assert client.post(f"/leads/{lead}/delete", headers=evil).status_code == 400
    assert client.get(f"/leads/{lead}", headers={"Host": "127.0.0.1:5000"}).status_code == 200
    monkeypatch.setenv("LEADTRACK_HOSTS", "leads.shop.example")
    named = create_app(str(tmp_path / "named.db")).test_client()
    assert named.get("/leads", headers={"Host": "leads.shop.example"}).status_code == 200


def test_whole_sale_intake_to_won_cost_and_report(client):
    """End-to-end customer lifecycle: public request -> idempotent receipt -> quote -> won -> attributed cost -> report & CSV."""
    import re
    form = client.get("/request").get_data(as_text=True)
    token = re.search(r'name="submission_id" value="([0-9a-f]{32})"', form)[1]
    submit = client.post("/request", data={"name": "Maple Plumbing Client", "phone": "555-0199", "service": "Plumbing",
                                           "description": "Replace kitchen shutoff valve", "submission_id": token})
    assert submit.status_code == 302 and f"receipt={token}" in submit.headers["Location"]
    receipt = client.get(submit.headers["Location"], headers={"Accept": "application/json"})
    assert receipt.status_code == 200 and receipt.get_json()["received"] is True
    with closing(db.connect(client.application.config["DB_PATH"])) as conn:
        lid = conn.execute("SELECT id FROM leads WHERE name='Maple Plumbing Client'").fetchone()["id"]
    edit = client.post(f"/leads/{lid}/edit", data={"name": "Maple Plumbing Client", "phone": "555-0199", "service": "Plumbing",
                                                   "status": "Contacted", "value": "340.00", "source": "Website", "follow_up": day(1)})
    assert edit.status_code == 302
    assert client.post(f"/leads/{lid}/status", data={"status": "Won"}).status_code == 302
    client.post(f"/leads/{lid}/cost", data={"reference": "inv-valve-01", "description": "Brass valve & tape", "amount": "48.25"})
    detail = client.get(f"/leads/{lid}").get_data(as_text=True)
    assert "$48.25" in detail and "Brass valve" in detail and token in detail
    reports = client.get("/reports").get_data(as_text=True)
    assert "Won job value" in reports and "340" in reports and "Won revenue" not in reports
    rows = parse_csv(client.get("/export.csv?status=Won"))
    assert len(rows) == 1 and rows[0]["name"] == "Maple Plumbing Client" and float(rows[0]["value"]) == 340.0
