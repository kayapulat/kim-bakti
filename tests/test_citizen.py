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
    monkeypatch.setenv("KIMBAKTI_ALERTS", str(tmp_path / "alerts.json"))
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


def test_alerts_are_filtered_per_citizen(services):
    _, cit, tmp = services
    assert cit.get("/alerts/PA").json()["available"] is False      # Denetçi henüz çalışmadı
    (tmp / "alerts.json").write_text(json.dumps({"alerts": [
        {"index": 3, "rule": "TUZAK", "subject": "PA"},
        {"index": 3, "rule": "MESAI_DISI", "subject": "PA"},
        {"index": 4, "rule": "TOPLU", "subject": "PB"}]}))
    r = cit.get("/alerts/PA").json()
    assert r["available"] and r["alerts"] == {"3": ["TUZAK", "MESAI_DISI"]}
    assert r["rules"]["TUZAK"]["level"] == "KRİTİK"


def test_staff_directory_and_demo_examples(services):
    _, cit, _ = services
    staff = cit.get("/staff").json()
    assert staff["S017"]["role"] == "Sekreter"
    labels = [x["label"] for x in cit.get("/demo-examples").json()]
    assert len(labels) == 4
