"""Adım 7 testleri: takma ad ve kural tabanlı tespit."""

from datetime import datetime, timedelta

from detect.rules import BULK_LIMIT, detect, staff_risk
from privacy.pseudonym import load_or_create_secret, naive_hash, pseudonym

TCKN = "10000000146"


# --- Takma ad -------------------------------------------------------------
def test_pseudonym_is_stable_and_hides_tckn(tmp_path):
    k = load_or_create_secret(tmp_path / "p.key")
    assert pseudonym(k, TCKN) == pseudonym(k, TCKN)          # Vatandaş kendini bulabilir
    assert TCKN not in pseudonym(k, TCKN)
    assert pseudonym(k, TCKN) != pseudonym(k, "10000000078")
    assert load_or_create_secret(tmp_path / "p.key") == k     # Anahtar kalıcı


def test_pseudonym_depends_on_secret(tmp_path):
    """Anahtarı bilmeyen, aynı numaradan aynı takma adı üretemez."""
    k1 = load_or_create_secret(tmp_path / "a.key")
    k2 = load_or_create_secret(tmp_path / "b.key")
    assert pseudonym(k1, TCKN) != pseudonym(k2, TCKN)


def test_naive_hash_is_reproducible_by_anyone():
    """Anahtarsız özeti herkes yeniden hesaplayabilir: bu yüzden yetersiz."""
    import hashlib
    assert naive_hash(TCKN) == hashlib.sha256(TCKN.encode()).hexdigest()


# --- Kurallar -------------------------------------------------------------
DAY = datetime(2026, 11, 3)


def ev(i, subject="P1", hour=10, ip="10.0.0.1", staff="S001", minutes=0, day=DAY):
    t = day.replace(hour=hour) + timedelta(minutes=minutes)
    return (i, {"staff_id": staff, "subject": subject, "hospital": "Hastane-A",
                "source_ip": ip, "timestamp": t.isoformat()})


CARE = {("P1", "Hastane-A", DAY.date().isoformat())}


def rules_of(alerts, index):
    return {a["rule"] for a in alerts if a["index"] == index}


def test_legit_access_raises_no_alert():
    assert detect([ev(0)], decoy_subjects=set(), care=CARE) == []


def test_each_rule_fires_on_its_threat():
    entries = [ev(0, subject="DECOY"), ev(1, ip="185.77.12.9"),
               ev(2, subject="P2"), ev(3, hour=2)]
    a = detect(entries, decoy_subjects={"DECOY"}, care=CARE)
    assert "TUZAK" in rules_of(a, 0)
    assert rules_of(a, 1) == {"YABANCI_ADRES"}
    assert rules_of(a, 2) == {"ILISKISIZ"}
    assert rules_of(a, 3) == {"MESAI_DISI"}


def test_bulk_rule_uses_sliding_one_hour_window():
    care = {(f"X{i}", "Hastane-A", DAY.date().isoformat()) for i in range(100)}
    fast = [ev(i, subject=f"X{i}", minutes=i) for i in range(BULK_LIMIT + 1)]       # 31 kişi, 31 dk
    a = detect(fast, set(), care)
    assert [x["index"] for x in a if x["rule"] == "TOPLU"] == [BULK_LIMIT]
    slow = [ev(i, subject=f"X{i}", minutes=3 * i) for i in range(BULK_LIMIT + 1)]   # 31 kişi, 90 dk
    assert not [x for x in detect(slow, set(), care) if x["rule"] == "TOPLU"]


def test_same_patient_many_times_is_not_bulk():
    """Bir hastaya 1 saatte 50 kez bakmak toplu çekme değildir (farklı kişi sayılır)."""
    entries = [ev(i, minutes=i) for i in range(50)]
    assert not [x for x in detect(entries, set(), CARE) if x["rule"] == "TOPLU"]


def test_staff_score_counts_each_rule_once():
    entries = [ev(i, subject="DECOY", hour=2, minutes=i) for i in range(5)] + [ev(9, staff="S002")]
    table = {r["staff_id"]: r for r in staff_risk(entries, detect(entries, {"DECOY"}, CARE))}
    s1 = table["S001"]
    assert s1["rules"]["TUZAK"] == 5
    assert s1["score"] == 100 + 20 + 10        # TUZAK + ILISKISIZ + MESAI_DISI, birer kez
    assert s1["level"] == "KRİTİK"
    assert table["S002"]["level"] == "YOK" and table["S002"]["score"] == 0
