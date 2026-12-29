"""LeadTrack - a simple lead tracker for home-service businesses (Flask + SQLite)."""
import csv
import io
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, url_for)

import db
import seed

CSV_COLUMNS = ["id", "name", "phone", "email", "address", "service", "description", "source",
               "value", "status", "follow_up", "notes", "created_at", "updated_at"]

STATUS_CLASS = {"New": "new", "Contacted": "contacted", "Estimate Scheduled": "scheduled",
                "Estimate Sent": "sent", "Follow-up": "followup", "Won": "won", "Lost": "lost"}
REQUEST_REFERENCE = re.compile(r"[0-9a-f]{32}")


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path
    # Signs only the one-time messages, so a new key at every start is enough. Set LEADTRACK_SECRET when several processes serve the app.
    app.secret_key = os.environ.get("LEADTRACK_SECRET") or os.urandom(32)
    # Any other name in the address is refused, so a website cannot pass itself off as this server (DNS rebinding).
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost", *os.environ.get("LEADTRACK_HOSTS", "").split()]

    with closing(db.connect(db_path)) as conn:
        db.init_db(conn)

    def get_db():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # ---------- template helpers ----------
    @app.template_filter("money")
    def money(v):
        return f"${(v or 0):,.0f}"

    @app.template_filter("day")
    def day(v):
        if not v:
            return "—"
        return date.fromisoformat(v[:10]).strftime("%b %d, %Y").replace(" 0", " ")

    @app.template_filter("when")
    def when(v):
        dt = datetime.strptime(v, "%Y-%m-%d %H:%M:%S")
        delta = (date.today() - dt.date()).days
        clock = dt.strftime("%I:%M %p").lstrip("0")
        if delta == 0:
            return f"Today, {clock}"
        if delta == 1:
            return f"Yesterday, {clock}"
        return dt.strftime("%b %d").replace(" 0", " ") + f", {clock}"

    @app.template_filter("fu_state")
    def fu_state(lead):
        fu = lead["follow_up"]
        if not fu or lead["status"] in ("Won", "Lost"):
            return ""
        t = db.today()
        return "overdue" if fu < t else "today" if fu == t else "upcoming"

    @app.template_filter("initials")
    def initials(name):
        parts = [p for p in name.replace("&", " ").split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @app.context_processor
    def inject():
        conn = get_db()
        return {"company": db.get_setting(conn, "company", "LeadTrack"), "STATUSES": db.STATUSES, "ACTIVITY_TYPES": db.ACTIVITY_TYPES, "SERVICES": db.SERVICES,
                "SOURCES": db.SOURCES, "STATUS_CLASS": STATUS_CLASS, "today": db.today(),
                "due_count": db.dashboard_stats(conn)["due"]}

    def safe_next(default):
        nxt = request.form.get("next") or ""
        return nxt if nxt.startswith("/") and not nxt.startswith("//") else default

    def filters_from(args):
        return dict(q=args.get("q", "").strip(), status=args.get("status", ""),
                    service=args.get("service", ""), followup=args.get("followup", ""),
                    sort=args.get("sort", "newest"))

    @app.before_request
    def own_pages_only():
        """Another website open in the same browser must not add, change or delete leads here."""
        if request.method == "POST" and request.path != "/request":
            source = request.headers.get("Origin")
            if (source and source != request.host_url.rstrip("/")) or request.headers.get("Sec-Fetch-Site") == "cross-site":
                abort(403)

    # ---------- pages ----------
    @app.get("/api/status")
    def status():
        """Confirm the configured sales and durable intake stores are readable."""
        path = app.config["DB_PATH"] or os.environ.get("LEADTRACK_DB") or db.DEFAULT_DB
        try:
            uri = Path(path).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as conn:
                conn.execute("SELECT leads.status, activities.type FROM leads "
                             "LEFT JOIN activities ON activities.lead_id=leads.id LIMIT 1").fetchone()
                conn.execute("SELECT reference, fingerprint, lead_id FROM website_requests LIMIT 1").fetchone()
        except (OSError, sqlite3.Error):
            return {"service": "leadtrack", "ready": False}, 503
        return {"service": "leadtrack", "ready": True}

    @app.route("/")
    def dashboard():
        conn = get_db()
        return render_template("dashboard.html", stats=db.dashboard_stats(conn),
                               due=db.followups_due(conn)[:5], activity=db.recent_activity(conn))

    @app.route("/leads")
    def leads():
        f = filters_from(request.args)
        conn = get_db()
        rows = db.search_leads(conn, **f)
        filtered = any(f[k] for k in ("q", "status", "service", "followup"))
        return render_template("leads.html", leads=rows, f=f, filtered=filtered,
                               total_value=sum(r["value"] for r in rows))

    @app.route("/leads/new", methods=["GET", "POST"])
    def lead_new():
        if request.method == "POST":
            data, errors = db.validate_lead(request.form)
            if not errors:
                lead_id = db.create_lead(get_db(), data)
                flash("Lead created.", "success")
                return redirect(url_for("lead_detail", lead_id=lead_id))
            return render_template("lead_form.html", lead=data, errors=errors, mode="new"), 400
        return render_template("lead_form.html", lead={"status": "New", "service": "HVAC", "source": "Google"},
                               errors={}, mode="new")

    @app.route("/leads/<int:lead_id>")
    def lead_detail(lead_id):
        conn = get_db()
        lead = db.get_lead(conn, lead_id) or abort(404)
        receipt = conn.execute("SELECT reference FROM website_requests WHERE lead_id = ?", (lead_id,)).fetchone()
        costs, cents = db.job_costs(conn, lead_id)
        return render_template("lead_detail.html", lead=lead, activities=db.get_activities(conn, lead_id),
                               request_reference=receipt["reference"] if receipt else "", costs=costs, cost_total=cents / 100)

    @app.post("/leads/<int:lead_id>/cost")
    def lead_cost(lead_id):
        conn = get_db()
        db.get_lead(conn, lead_id) or abort(404)
        try:
            db.record_job_cost(conn, lead_id, request.form.get("reference", ""),
                               request.form.get("description", ""), request.form.get("amount", ""))
            flash("Recorded job cost.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("lead_detail", lead_id=lead_id) + "#costs")

    @app.route("/leads/<int:lead_id>/edit", methods=["GET", "POST"])
    def lead_edit(lead_id):
        conn = get_db()
        lead = db.get_lead(conn, lead_id) or abort(404)
        if request.method == "POST":
            data, errors = db.validate_lead(request.form)
            if not errors:
                db.update_lead(conn, lead_id, data)
                flash("Lead updated.", "success")
                return redirect(url_for("lead_detail", lead_id=lead_id))
            return render_template("lead_form.html", lead={**data, "id": lead_id}, errors=errors, mode="edit"), 400
        return render_template("lead_form.html", lead=dict(lead), errors={}, mode="edit")

    @app.post("/leads/<int:lead_id>/delete")
    def lead_delete(lead_id):
        try:
            deleted = db.delete_lead(get_db(), lead_id)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("lead_detail", lead_id=lead_id))
        if not deleted:
            abort(404)
        flash("Lead deleted.", "success")
        return redirect(url_for("leads"))

    @app.post("/leads/<int:lead_id>/status")
    def lead_status(lead_id):
        if not db.set_status(get_db(), lead_id, request.form.get("status", "")):
            abort(400)
        flash("Status updated.", "success")
        return redirect(safe_next(url_for("lead_detail", lead_id=lead_id)))

    @app.post("/leads/<int:lead_id>/activity")
    def lead_activity(lead_id):
        conn = get_db()
        db.get_lead(conn, lead_id) or abort(404)
        type_, note = request.form.get("type", ""), request.form.get("note", "").strip()
        if type_ not in db.ACTIVITY_TYPES:
            abort(400)
        if type_ == "Note" and not note:
            flash("Please write a note first.", "error")
        else:
            db.add_activity(conn, lead_id, type_, note)
            conn.commit()
            flash(f"{type_} logged.", "success")
        return redirect(url_for("lead_detail", lead_id=lead_id) + "#activity")

    @app.post("/leads/<int:lead_id>/followup")
    def lead_followup(lead_id):
        conn = get_db()
        db.get_lead(conn, lead_id) or abort(404)
        action = request.form.get("action", "")
        if action == "snooze":
            days = max(1, min(int(request.form.get("days", 3) or 3), 365))
            db.set_follow_up(conn, lead_id, (date.today() + timedelta(days=days)).isoformat())
            flash(f"Follow-up moved to {days} day(s) from today.", "success")
        elif action == "clear":
            db.set_follow_up(conn, lead_id, None)
            flash("Follow-up cleared.", "success")
        elif action == "set":
            try:
                db.set_follow_up(conn, lead_id, date.fromisoformat(request.form.get("date", "")).isoformat())
                flash("Follow-up date saved.", "success")
            except ValueError:
                flash("Enter a valid date.", "error")
        else:
            abort(400)
        return redirect(safe_next(url_for("lead_detail", lead_id=lead_id)))

    @app.route("/followups")
    def followups():
        conn = get_db()
        rows = db.followups_due(conn)
        upcoming = db.search_leads(conn, followup="upcoming")
        upcoming.sort(key=lambda r: r["follow_up"])
        return render_template("followups.html", due=rows, upcoming=upcoming[:10])

    @app.route("/reports")
    def reports():
        return render_template("reports.html", r=db.report_stats(get_db()))

    @app.route("/export.csv")
    def export_csv():
        rows = db.search_leads(get_db(), **filters_from(request.args))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow([_csv_safe(r[c]) for c in CSV_COLUMNS])
        name = f"leads-{date.today().isoformat()}.csv"
        # BOM so Excel opens UTF-8 correctly
        return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={name}"})

    # ---------- customer request form (public-facing page) ----------
    @app.route("/request", methods=["GET", "POST"])
    def request_form():
        conn = get_db()
        form_data, errors = {}, {}
        reference = ""
        form_message = ""
        status = 200
        if request.method == "POST":
            if request.form.get("website"):  # honeypot: real people leave this hidden field empty
                return redirect(url_for("request_thanks"))
            form_data = request.form.to_dict()
            form_data.update(status="New", source="Website", value="0")
            clean, errors = db.validate_lead(form_data)
            if not clean["phone"] and not clean["email"]:
                errors["phone"] = "Please give us a phone number or email so we can reach you."
            reference = request.form.get("submission_id", "")
            if reference and not REQUEST_REFERENCE.fullmatch(reference):
                form_message = "The form reference is invalid. Review your details and submit again."
                reference = ""
                status = 400
            elif not errors:
                clean["follow_up"] = db.today()  # new inquiries show up as due immediately
                try:
                    accepted = db.create_website_request(conn, clean, reference)
                except sqlite3.OperationalError:
                    app.logger.exception("Website request transaction failed")
                    form_message = "We could not save your request. Try again in a moment."
                    status = 503
                else:
                    if accepted:
                        args = {"receipt": reference} if reference else {}
                        return redirect(url_for("request_thanks", **args))
                    form_message = "This form already sent a different request. Review these details and submit again to send a new request."
                    reference = ""
                    status = 409
        return render_template("request_form.html", lead=form_data, errors=errors, form_message=form_message,
                               submission_id=reference or uuid4().hex), (400 if errors else status)

    @app.route("/request/thanks")
    def request_thanks():
        reference = request.args.get("receipt", "")
        valid = bool(REQUEST_REFERENCE.fullmatch(reference))
        received = valid and bool(get_db().execute(
            "SELECT 1 FROM website_requests WHERE reference = ?", (reference,)).fetchone())
        wants_json = request.accept_mimetypes.best_match(["text/html", "application/json"]) == "application/json"
        if wants_json:
            response = jsonify(service="leadtrack", received=received, reference=reference if valid else "")
            response.status_code = (200 if received else 404) if valid else 400
            response.headers["Cache-Control"] = "no-store"
            response.vary.add("Accept")
            return response
        if reference and not received:
            abort(404)
        response = app.make_response(render_template("request_thanks.html", request_reference=reference))
        response.vary.add("Accept")
        if reference:
            response.headers["Cache-Control"] = "no-store"
        return response

    # ---------- settings ----------
    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        conn = get_db()
        if request.method == "POST":
            name = request.form.get("company", "").strip()[:60] or "LeadTrack"
            db.set_setting(conn, "company", name)
            flash("Settings saved.", "success")
            return redirect(url_for("settings"))
        return render_template("settings.html")

    # ---------- CSV import ----------
    @app.route("/import", methods=["GET", "POST"])
    def import_page():
        result = None
        if request.method == "POST":
            f = request.files.get("file")
            if not f or not f.filename:
                flash("Choose a CSV file first.", "error")
            else:
                try:
                    text = f.read().decode("utf-8-sig")
                except UnicodeDecodeError:
                    f.seek(0)
                    text = f.read().decode("latin-1")
                rows = list(csv.DictReader(io.StringIO(text)))
                if not rows:
                    flash("That file has no data rows.", "error")
                else:
                    n, skipped = db.import_leads(get_db(), rows)
                    result = {"imported": n, "skipped": skipped}
        return render_template("import.html", result=result)

    @app.route("/import/template.csv")
    def import_template():
        body = ("name,phone,email,address,service,description,source,value,status,follow_up,notes\n"
                "Jane Smith,(555) 123-4567,jane@example.com,12 Oak St,Plumbing,Leaky faucet,Referral,450,New,,Call after 5pm\n")
        return Response(body, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=leadtrack-import-template.csv"})

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("404.html"), 404

    return app


def _csv_safe(v):
    """Neutralise spreadsheet formula injection from user-entered text."""
    if v is None:
        return ""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


if __name__ == "__main__":
    application = create_app()
    if not os.environ.get("LEADTRACK_NO_DEMO"):
        with closing(db.connect()) as c, c:
            if seed.seed_if_empty(c):
                print("Loaded demo data.")
    port = int(os.environ.get("PORT", 5000))
    print(f"LeadTrack running at http://127.0.0.1:{port}")
    application.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False)
