"""Adım 8 testleri: vatandaş servisi ve defterde takma adla arama."""

import importlib
import json

import pytest
from fastapi.testclient import TestClient

TCKN = "10000000146"


@pytest.fixture
def services(tmp_path, monkeypatch):
    monkeypatch.setenv("KIMBAKTI_LOG_DB", str(tmp_path / "log.db"))
    monkeypatch.setenv("KIMBAKTI_LOG_KEY", str(tmp_path / "log.key"))
    monkeypatch.setenv("KIMBAKTI_PSEUDO_KEY", str(tmp_path / "pseudonym.key"))
    import privacy.pseudonym
    importlib.reload(privacy.pseudonym)
    import ledger.server
    import citizen.server
    log = importlib.reload(ledger.server)
    cit = importlib.reload(citizen.server)
    return TestClient(log.app), TestClient(cit.app), tmp_path


def test_login_gives_same_pseudonym_as_gateway_uses(services):
    _, cit, _ = services
    from privacy.pseudonym import load_or_create_secret, pseudonym
    r = cit.post("/login", json={"tckn": TCKN})
    assert r.status_code == 200
    assert r.json()["subject"] == pseudonym(load_or_create_secret(), TCKN)
    assert TCKN not in r.json()["masked"]


def test_login_rejects_invalid_tckn(services):
    _, cit, _ = services
    assert cit.post("/login", json={"tckn": "12345678901"}).status_code == 400


def test_log_finds_entries_by_subject_also_after_restart(services, tmp_path):
    log, _, _ = services
    for s in ["PA", "PB", "PA"]:
        log.post("/entries", json={"subject": s, "staff_id": "S001"})
    log.post("/entries", json={"note": "takma adsız kayıt"})
    assert [e["index"] for e in log.get("/subject/PA").json()["entries"]] == [0, 2]
    # Sunucu yeniden başlayınca dizin defterden yeniden kurulur
    import ledger.server
    log2 = TestClient(importlib.reload(ledger.server).app)
    assert [e["index"] for e in log2.get("/subject/PA").json()["entries"]] == [0, 2]
    assert log2.get("/subject/PX").json()["entries"] == []


def test_alerts_are_computed_live_from_the_log(services, monkeypatch):
    _, cit_client, _ = services
    import citizen.server as cit
    entries = [(0, {"staff_id": "S001", "subject": "PA", "hospital": "Hastane-A",
                    "source_ip": "10.0.0.1", "timestamp": "2026-11-03T02:00:00"}),
               (1, {"staff_id": "S002", "subject": "PB", "hospital": "Hastane-A",
                    "source_ip": "185.77.12.9", "timestamp": "2026-11-03T10:00:00"})]
    monkeypatch.setattr(cit, "log_entries", lambda: (("k", 1), entries))
    r = cit_client.get("/alerts/PA").json()
    assert r["available"] and set(r["alerts"]["0"]) == {"MESAI_DISI", "ILISKISIZ"}
    assert "1" not in r["alerts"]                          # Başkasının alarmı görünmez
    assert r["rules"]["TUZAK"]["level"] == "KRİTİK"


def test_alerts_unavailable_when_log_is_down(services, monkeypatch):
    _, cit_client, _ = services
    import requests
    import citizen.server as cit

    def down():
        raise requests.ConnectionError("kapalı")
    monkeypatch.setattr(cit, "log_entries", down)
    monkeypatch.setattr(cit, "_cache", {"key": None, "alerts": []})
    assert cit_client.get("/alerts/PA").json()["available"] is False


def test_staff_directory_and_demo_examples(services):
    _, cit, _ = services
    staff = cit.get("/staff").json()
    assert staff["S017"]["role"] == "Sekreter"
    labels = [x["label"] for x in cit.get("/demo-examples").json()]
    assert len(labels) == 4
