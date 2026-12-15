from tests.conftest import VALID


def make(client, **over):
    return client.post("/patients", json={**VALID, **over})


def test_envelope_and_create_get(client):
    r = make(client)
    assert r.status_code == 201 and r.json()["error"] is None
    pid = r.json()["data"]["patient_id"]
    got = client.get(f"/patients/{pid}").json()
    assert got["data"]["first_name"] == "Test" and got["data"]["source"] == "api"
    assert got["data"]["preferred_language"] == "English"


def test_validation_errors_are_field_maps(client):
    r = make(client, phone_number="12", state="ZZ")
    assert r.status_code == 422
    assert set(r.json()["error"]) == {"phone_number", "state"}


def test_unknown_fields_rejected(client):
    assert make(client, is_admin=True).status_code == 422


def test_duplicate_returns_409_but_family_member_allowed(client):
    assert make(client).status_code == 201
    assert make(client).status_code == 409
    assert make(client, first_name="Kid", date_of_birth="2015-01-01").status_code == 201  # same phone, other person
    assert make(client, last_name="Other").status_code == 201


def test_list_filter_search_pagination(client):
    for i in range(5):
        make(client, last_name=f"Name{chr(97 + i)}", phone_number=f"40455501{i:02d}")
    body = client.get("/patients?limit=2&offset=0").json()
    assert body["meta"]["total"] == 5 and len(body["data"]) == 2
    assert len(client.get("/patients?q=namec").json()["data"]) == 1
    assert len(client.get("/patients?phone_number=(404) 555-0103").json()["data"]) == 1
    assert client.get("/patients?date_of_birth=bad").status_code == 422


def test_partial_update_soft_delete_and_audit(client):
    pid = make(client).json()["data"]["patient_id"]
    r = client.put(f"/patients/{pid}", json={"city": "Macon"})
    assert r.status_code == 200 and r.json()["data"]["city"] == "Macon"
    assert client.put(f"/patients/{pid}", json={"state": "ZZ"}).status_code == 422
    assert client.delete(f"/patients/{pid}").status_code == 200
    assert client.get(f"/patients/{pid}").status_code == 404
    assert len(client.get("/patients?include_deleted=true").json()["data"]) == 1
    from app.db import session_factory
    from app.models import AuditEvent

    db = session_factory()()
    actions = [a.action for a in db.query(AuditEvent).order_by(AuditEvent.at)]
    assert actions == ["patient_created", "patient_updated", "patient_deleted"]
    assert "Macon" not in str([a.detail for a in db.query(AuditEvent)])  # field names only


def test_stats(client):
    make(client)
    s = client.get("/patients/stats").json()["data"]
    assert s["total"] == 1 and s["today"] == 1 and s["by_source"] == {"api": 1}
    assert s["last_7_days"][-1]["count"] == 1


def test_api_key_protects_patients_only(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "s3cret")
    assert client.get("/patients").status_code == 401
    assert client.get("/patients", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/patients", headers={"X-API-Key": "s3cret"}).status_code == 200
    assert client.get("/api/health").status_code == 200


def test_security_headers_and_no_store(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_rate_limit(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "3")
    codes = [client.post("/api/session").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_pages_served(client):
    assert client.get("/").status_code == 200 and client.get("/dashboard").status_code == 200
