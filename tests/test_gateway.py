"""Adım 4 testleri: "önce kayıt, sonra veri" kuralı gerçekten uygulanıyor mu?

İki sunucuyu da gerçekten başlatmadan, FastAPI'nin TestClient'ı ile
bellekte çalıştırırız.
"""

import importlib
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def system(tmp_path, monkeypatch):
    # Her test için temiz bir defter ve anahtar
    monkeypatch.setenv("KIMBAKTI_LOG_DB", str(tmp_path / "log.db"))
    monkeypatch.setenv("KIMBAKTI_LOG_KEY", str(tmp_path / "log.key"))
    monkeypatch.setenv("KIMBAKTI_PSEUDO_KEY", str(tmp_path / "pseudonym.key"))
    import privacy.pseudonym
    importlib.reload(privacy.pseudonym)
    import ledger.server
    import gateway.app
    log_server = importlib.reload(ledger.server)
    gw = importlib.reload(gateway.app)
    log_http = TestClient(log_server.app)
    gw.app.state.log = gw.LogClient("", session=log_http)
    return TestClient(gw.app), log_http, gw


def any_patient(gw):
    return next(iter(gw.PATIENTS))


def test_access_is_logged_before_data_is_returned(system):
    client, log_http, gw = system
    tckn = any_patient(gw)
    r = client.post("/access", json={"staff_id": "S001", "tckn": tckn,
                                     "category": "lab", "purpose": "treatment"})
    assert r.status_code == 200
    assert r.json()["record"]["tckn"] == tckn
    # Kayıt gerçekten defterde mi?
    idx = r.json()["receipt"]["index"]
    raw = log_http.get(f"/entries/{idx}").json()["data"]
    stored = json.loads(raw)
    assert stored["staff_id"] == "S001"
    # Adım 7: deftere T.C. numarası değil, takma ad yazılmış olmalı
    assert tckn not in raw
    from privacy.pseudonym import pseudonym
    assert stored["subject"] == pseudonym(gw.PSEUDO_SECRET, tckn)


def test_no_data_when_log_is_down(system):
    client, _, gw = system

    class DeadLog(gw.LogClient):
        def append(self, entry):
            raise ConnectionError("defter sunucusu kapalı")

    gw.app.state.log = DeadLog("")
    r = client.post("/access", json={"staff_id": "S001", "tckn": any_patient(gw),
                                     "category": "lab", "purpose": "treatment"})
    assert r.status_code == 503
    assert "record" not in r.json()


def test_no_data_when_receipt_is_forged(system):
    """Defter kılığına giren biri sahte fiş verirse veri verilmez."""
    client, log_http, gw = system
    real = gw.LogClient("", session=log_http)

    class ForgingLog(gw.LogClient):
        public_key = real.public_key

        def append(self, entry):
            r = real.append(entry)
            r["signature"] = "00" * 64           # imza sahte
            return r

    gw.app.state.log = ForgingLog("")
    r = client.post("/access", json={"staff_id": "S001", "tckn": any_patient(gw),
                                     "category": "lab", "purpose": "treatment"})
    assert r.status_code == 503


def test_unknown_staff_is_rejected(system):
    client, _, gw = system
    r = client.post("/access", json={"staff_id": "S999", "tckn": any_patient(gw),
                                     "category": "lab", "purpose": "treatment"})
    assert r.status_code == 403


def test_lookup_of_nonexistent_patient_is_still_logged(system):
    """Olmayan bir T.C. numarasını aramak da iz bırakmalı (tarama girişimi)."""
    client, log_http, _ = system
    before = log_http.get("/checkpoint").json()["size"]
    r = client.post("/access", json={"staff_id": "S001", "tckn": "10000000146",
                                     "category": "demographics", "purpose": "registration"})
    assert r.status_code == 404
    assert log_http.get("/checkpoint").json()["size"] == before + 1


def test_checkpoint_is_signed_by_log(system):
    from ledger.signing import verify
    _, log_http, _ = system
    pk = log_http.get("/public-key").json()["public_key"]
    cp = log_http.get("/checkpoint").json()
    sig = cp.pop("signature")
    assert verify(pk, cp, sig)


def test_staff_screen_helpers(system):
    client, _, gw = system
    staff = client.get("/staff").json()
    assert len(staff) == 20 and {"name", "role", "hospital"} <= set(staff[0])
    pts = client.get("/staff/S002/patients").json()
    assert pts["with_appointment"] and pts["without_appointment"]
    t = pts["with_appointment"][0]["tckn"]
    assert all(a["tckn"] == t for a in client.get(f"/appointments/{t}").json())
    assert client.get("/staff/S999/patients").status_code == 404
