"""SQLite data layer for LeadTrack. Plain sqlite3, no ORM."""
import hashlib
import json
import math
import os
import sqlite3
from decimal import Decimal, InvalidOperation
from datetime import date, datetime

STATUSES = ["New", "Contacted", "Estimate Scheduled", "Estimate Sent", "Follow-up", "Won", "Lost"]
OPEN_STATUSES = [s for s in STATUSES if s not in ("Won", "Lost")]
ACTIVITY_TYPES = ["Phone call", "Email", "Text", "Estimate", "Appointment", "Note"]
SERVICES = ["HVAC", "Plumbing", "Roofing", "Electrical", "Remodeling", "Landscaping", "Auto Repair", "Cleaning", "Painting", "Other"]
SOURCES = ["Google", "Referral", "Facebook", "Yelp", "Website", "Nextdoor", "Phone call", "Yard sign", "Other"]

DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "leadtrack.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    address TEXT DEFAULT '',
    service TEXT DEFAULT 'Other',
    description TEXT DEFAULT '',
    source TEXT DEFAULT 'Other',
    value REAL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'New',
    follow_up TEXT,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE RESTRICT,
    reference TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK(cents > 0),
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS website_requests (
    reference TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    lead_id INTEGER UNIQUE REFERENCES leads(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
CREATE INDEX IF NOT EXISTS idx_leads_follow_up ON leads(follow_up);
CREATE INDEX IF NOT EXISTS idx_activities_lead ON activities(lead_id, created_at);
"""

LEAD_FIELDS = ["name", "phone", "email", "address", "service", "description",
               "source", "value", "status", "follow_up", "notes"]


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today():
    return date.today().isoformat()


def connect(path=None):
    path = path or os.environ.get("LEADTRACK_DB") or DEFAULT_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def validate_lead(form):
    """Return (clean_dict, errors_dict) from raw form data."""
    errors = {}
    clean = {f: (form.get(f) or "").strip() for f in LEAD_FIELDS}
    if not clean["name"]:
        errors["name"] = "Customer name is required."
    if clean["status"] not in STATUSES:
        errors["status"] = "Choose a valid status."
    raw = clean["value"].replace("$", "").replace(",", "")
    try:
        clean["value"] = float(raw) if raw else 0.0
        if not math.isfinite(clean["value"]) or clean["value"] < 0:
            raise ValueError
    except ValueError:
        errors["value"] = "Enter a valid dollar amount."
    if clean["follow_up"]:
        try:
            date.fromisoformat(clean["follow_up"])
        except ValueError:
            errors["follow_up"] = "Enter a valid date."
    else:
        clean["follow_up"] = None
    if clean["email"] and "@" not in clean["email"]:
        errors["email"] = "Enter a valid email address."
    return clean, errors


def add_activity(conn, lead_id, type_, note=""):
    conn.execute("INSERT INTO activities (lead_id, type, note, created_at) VALUES (?,?,?,?)",
                 (lead_id, type_, note, now()))
    conn.execute("UPDATE leads SET updated_at=? WHERE id=?", (now(), lead_id))


def create_lead(conn, data, created_at=None, *, commit=True):
    ts = created_at or now()
    cur = conn.execute(
        """INSERT INTO leads (name, phone, email, address, service, description, source, value,
           status, follow_up, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (*[data[f] for f in LEAD_FIELDS], ts, ts))
    lead_id = cur.lastrowid
    conn.execute("INSERT INTO activities (lead_id, type, note, created_at) VALUES (?,?,?,?)",
                 (lead_id, "Created", "Lead created", ts))
    if commit:
        conn.commit()
    return lead_id


def create_website_request(conn, data, reference):
    """Record one valid form submission and its activity in the same transaction."""
    fields = {name: data[name] for name in ("name", "phone", "email", "address", "service", "description", "notes")}
    fingerprint = hashlib.sha256(json.dumps([reference, fields], sort_keys=True).encode()).hexdigest()
    with conn:
        if reference:
            claim = conn.execute(
                "INSERT INTO website_requests (reference, fingerprint) VALUES (?, ?) ON CONFLICT(reference) DO NOTHING",
                (reference, fingerprint),
            )
            if not claim.rowcount:
                previous = conn.execute("SELECT fingerprint FROM website_requests WHERE reference = ?", (reference,)).fetchone()
                return previous["fingerprint"] == fingerprint

        lead_id = create_lead(conn, data, commit=False)
        add_activity(conn, lead_id, "Note", "Submitted via the website request form.")
        if reference:
            conn.execute("UPDATE website_requests SET lead_id = ? WHERE reference = ?", (lead_id, reference))
    return True


def update_lead(conn, lead_id, data):
    old = get_lead(conn, lead_id)
    if old is None:
        return False
    conn.execute(
        """UPDATE leads SET name=?, phone=?, email=?, address=?, service=?, description=?, source=?,
           value=?, status=?, follow_up=?, notes=?, updated_at=? WHERE id=?""",
        (*[data[f] for f in LEAD_FIELDS], now(), lead_id))
    if old["status"] != data["status"]:
        add_activity(conn, lead_id, "Status change", f"{old['status']} → {data['status']}")
    conn.commit()
    return True


def set_status(conn, lead_id, status):
    old = get_lead(conn, lead_id)
    if old is None or status not in STATUSES:
        return False
    if old["status"] != status:
        conn.execute("UPDATE leads SET status=?, updated_at=? WHERE id=?", (status, now(), lead_id))
        add_activity(conn, lead_id, "Status change", f"{old['status']} → {status}")
        conn.commit()
    return True


def set_follow_up(conn, lead_id, day):
    conn.execute("UPDATE leads SET follow_up=?, updated_at=? WHERE id=?", (day, now(), lead_id))
    conn.commit()


def delete_lead(conn, lead_id):
    if conn.execute("SELECT 1 FROM job_costs WHERE lead_id=? LIMIT 1", (lead_id,)).fetchone():
        raise ValueError("This lead has recorded costs and must be retained for its history.")
    cur = conn.execute("DELETE FROM leads WHERE id=?", (lead_id,))
    conn.commit()
    return cur.rowcount > 0


def get_lead(conn, lead_id):
    return conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()


def job_costs(conn, lead_id):
    rows = conn.execute("SELECT * FROM job_costs WHERE lead_id=? ORDER BY id DESC", (lead_id,)).fetchall()
    return rows, sum(r["cents"] for r in rows)


def record_job_cost(conn, lead_id, reference, description, amount):
    reference, description = reference.strip(), description.strip()
    if not reference or len(reference) > 100 or not description or len(description) > 300:
        raise ValueError("Enter a reference and description within the displayed limits.")
    try:
        value = Decimal(str(amount))
        if not value.is_finite() or value <= 0 or value > Decimal("10000000") or value != value.quantize(Decimal("0.01")):
            raise ValueError("Enter a positive amount with at most two decimal places.")
        cents = int(value * 100)
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("Enter a valid dollar amount.") from exc
    if not get_lead(conn, lead_id):
        raise ValueError("Lead not found.")
    old = conn.execute("SELECT lead_id,description,cents FROM job_costs WHERE reference=?", (reference,)).fetchone()
    if old:
        if (old["lead_id"], old["description"], old["cents"]) != (lead_id, description, cents):
            raise ValueError("This reference is already used for a different cost.")
        return
    try:
        conn.execute("INSERT INTO job_costs(lead_id,reference,description,cents,recorded_at) VALUES(?,?,?,?,?)",
                     (lead_id, reference, description, cents, now()))
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        old = conn.execute("SELECT lead_id,description,cents FROM job_costs WHERE reference=?", (reference,)).fetchone()
        if old and (old["lead_id"], old["description"], old["cents"]) == (lead_id, description, cents):
            return
        raise ValueError("The reference is already used or the lead is unavailable.") from exc


def get_activities(conn, lead_id):
    return conn.execute("SELECT * FROM activities WHERE lead_id=? ORDER BY created_at DESC, id DESC",
                        (lead_id,)).fetchall()


def search_leads(conn, q="", status="", service="", followup="", sort="newest"):
    sql, args = "SELECT * FROM leads WHERE 1=1", []
    if q:
        like = f"%{q}%"
        sql += " AND (name LIKE ? OR phone LIKE ? OR email LIKE ? OR address LIKE ? OR description LIKE ? OR notes LIKE ?)"
        args += [like] * 6
    if status in STATUSES:
        sql += " AND status=?"
        args.append(status)
    if service:
        sql += " AND service=?"
        args.append(service)
    t = today()
    if followup == "due":
        sql += " AND follow_up IS NOT NULL AND follow_up<=? AND status NOT IN ('Won','Lost')"
        args.append(t)
    elif followup == "overdue":
        sql += " AND follow_up IS NOT NULL AND follow_up<? AND status NOT IN ('Won','Lost')"
        args.append(t)
    elif followup == "upcoming":
        sql += " AND follow_up>? AND status NOT IN ('Won','Lost')"
        args.append(t)
    elif followup == "none":
        sql += " AND follow_up IS NULL"
    order = {"value": "value DESC, id DESC", "oldest": "created_at ASC, id ASC"}.get(
        sort, "created_at DESC, id DESC")
    return conn.execute(sql + " ORDER BY " + order, args).fetchall()


def followups_due(conn):
    return conn.execute(
        """SELECT * FROM leads WHERE follow_up IS NOT NULL AND follow_up<=?
           AND status NOT IN ('Won','Lost') ORDER BY follow_up ASC, value DESC""", (today(),)).fetchall()


def status_counts(conn):
    counts = {s: 0 for s in STATUSES}
    for r in conn.execute("SELECT status, COUNT(*) c FROM leads GROUP BY status"):
        counts[r["status"]] = r["c"]
    return counts


def dashboard_stats(conn):
    counts = status_counts(conn)
    due = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE follow_up IS NOT NULL AND follow_up<=? AND status NOT IN ('Won','Lost')",
        (today(),)).fetchone()[0]
    money = lambda w: conn.execute(f"SELECT COALESCE(SUM(value),0) FROM leads WHERE {w}").fetchone()[0]
    return {"total": sum(counts.values()), "counts": counts, "due": due,
            "pipeline": money("status NOT IN ('Won','Lost')"), "won_revenue": money("status='Won'")}


def recent_activity(conn, limit=8):
    return conn.execute(
        """SELECT a.*, l.name AS lead_name FROM activities a JOIN leads l ON l.id=a.lead_id
           ORDER BY a.created_at DESC, a.id DESC LIMIT ?""", (limit,)).fetchall()


def report_stats(conn):
    counts = status_counts(conn)
    total = sum(counts.values())
    won, lost = counts["Won"], counts["Lost"]

    def total_value(where):
        return conn.execute(f"SELECT COALESCE(SUM(value),0) FROM leads WHERE {where}").fetchone()[0]

    def breakdown(col):
        return conn.execute(
            f"""SELECT {col} AS label, COUNT(*) AS leads,
                SUM(CASE WHEN status='Won' THEN 1 ELSE 0 END) AS won,
                COALESCE(SUM(CASE WHEN status='Won' THEN value END),0) AS revenue
                FROM leads GROUP BY {col} ORDER BY leads DESC, label""").fetchall()

    return {
        "total": total, "counts": counts, "won": won, "lost": lost,
        "conversion": round(100.0 * won / total, 1) if total else 0.0,
        "win_rate": round(100.0 * won / (won + lost), 1) if (won + lost) else 0.0,
        "pipeline": total_value("status NOT IN ('Won','Lost')"),
        "won_revenue": total_value("status='Won'"),
        "lost_value": total_value("status='Lost'"),
        "by_source": breakdown("source"), "by_service": breakdown("service"),
    }


# ---------- settings ----------
def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute("INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, value))
    conn.commit()


# ---------- CSV import ----------
IMPORT_ALIASES = {
    "name": ["name", "customer", "customer name", "full name", "contact"],
    "phone": ["phone", "phone number", "mobile", "cell", "telephone"],
    "email": ["email", "e-mail", "email address"],
    "address": ["address", "street address", "location"],
    "service": ["service", "service requested", "job type", "type"],
    "description": ["description", "problem", "details", "job description", "request"],
    "source": ["source", "lead source", "referral source"],
    "value": ["value", "estimated value", "estimate", "est. value", "job value", "amount", "quote"],
    "status": ["status", "stage"],
    "follow_up": ["follow_up", "follow-up", "follow up", "follow-up date", "followup", "follow up date"],
    "notes": ["notes", "note", "comments"],
}


def _match(value, options):
    """Case-insensitive match against a list of allowed values; None if no match."""
    v = (value or "").strip().lower()
    return next((o for o in options if o.lower() == v), None)


def import_leads(conn, rows):
    """rows: list of dicts keyed by raw CSV header. Returns (imported, skipped[(row_no, reason)])."""
    header_map = {}
    for h in (rows[0].keys() if rows else []):
        key = (h or "").strip().lower()
        for field, names in IMPORT_ALIASES.items():
            if key in names:
                header_map.setdefault(field, h)
    if rows and "name" not in header_map:
        return 0, [(1, "No customer name column found. Name a column 'name' or 'customer'.")]
    imported, skipped = 0, []
    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        form = {f: (raw.get(h) or "").strip() for f, h in header_map.items()}
        form["service"] = _match(form.get("service"), SERVICES) or ("Other" if form.get("service") else "Other")
        form["source"] = _match(form.get("source"), SOURCES) or "Other"
        form["status"] = _match(form.get("status"), STATUSES) or "New"
        clean, errors = validate_lead(form)
        if errors:
            skipped.append((i, "; ".join(errors.values())))
            continue
        create_lead(conn, clean)
        imported += 1
    return imported, skipped
