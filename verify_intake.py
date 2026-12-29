"""Verify the LeadTrack intake workflow against a disposable local database."""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from app import create_app
import db


def verify_intake():
    name = f"Intake fixture {uuid4().hex[:8]}"
    with TemporaryDirectory(prefix="leadtrack-intake-") as work:
        database = str(Path(work) / "fixture.sqlite3")
        client = create_app(database).test_client()
        readiness = client.get("/api/status")
        form = client.get("/request").get_data(as_text=True)
        token = re.search(r'name="submission_id" value="([0-9a-f]{32})"', form)
        reference = token[1] if token else ""
        request_data = {
            "submission_id": reference,
            "name": name,
            "phone": "555-0143",
            "service": "HVAC",
            "description": "Synthetic intake verification",
        }
        post = client.post("/request", data=request_data)
        retry = client.post("/request", data=request_data)
        target = post.headers.get("Location", "")
        confirmation = client.get(target) if target else None
        with closing(db.connect(database)) as conn:
            rows = conn.execute(
                "SELECT id, status, source, follow_up FROM leads WHERE name = ?", (name,)
            ).fetchall()
            row = dict(rows[0]) if len(rows) == 1 else None
        visible = name.encode() in client.get("/leads").data
        due = name.encode() in client.get("/followups").data
        detail = client.get(f"/leads/{row['id']}") if row else None
        checks = {
            "application_ready": readiness.status_code == 200 and readiness.get_json().get("ready") is True,
            "request_accepted": (post.status_code == 302 and bool(confirmation) and confirmation.status_code == 200),
            "retry_kept_original_receipt": bool(reference) and retry.status_code == 302 and retry.headers.get("Location") == target,
            "receipt_matches_lead": bool(reference and confirmation and detail and reference.encode() in confirmation.data
                                         and reference.encode() in detail.data),
            "exactly_one_lead": row is not None,
            "assigned_for_follow_up": bool(row and row["status"] == "New" and row["source"] == "Website"
                                           and row["follow_up"] and due),
            "lead_visible": visible,
        }
    return {"ok": all(checks.values()), "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "environment": "disposable local LeadTrack database", "checks": checks, "fixture": row}


if __name__ == "__main__":
    report = verify_intake()
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["ok"] else 1)
