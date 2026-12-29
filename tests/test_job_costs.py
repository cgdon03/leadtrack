import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import db
from app import create_app


def test_job_cost_history_and_validation(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    client = app.test_client()
    response = client.post("/leads/new", data={"name": "Test", "service": "HVAC", "status": "Won"})
    lid = int(response.headers["Location"].rstrip("/").split("/")[-1])
    url = f"/leads/{lid}/cost"
    data = {"reference": "receipt-1", "description": "Materials", "amount": "12.50"}
    client.post(url, data=data)
    client.post(url, data=data)
    client.post(url, data={**data, "amount": "13.00"})
    for amount in ("NaN", "Infinity", "-1", "0", "1.001", "bad"):
        client.post(url, data={**data, "reference": "other", "amount": amount})
    with db.connect(app.config["DB_PATH"]) as conn:
        rows, cents = db.job_costs(conn, lid)
        assert len(rows) == 1 and cents == 1250
        with pytest.raises(ValueError, match="recorded costs"):
            db.delete_lead(conn, lid)
    page = client.get(f"/leads/{lid}").get_data(as_text=True)
    assert "Materials" in page and "$12.50" in page
    client.post(f"/leads/{lid}/delete")
    assert client.get(f"/leads/{lid}").status_code == 200
