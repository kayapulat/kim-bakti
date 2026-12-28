"""Adım 5 testleri: tanıklar silmeyi, geri almayı ve farklı defter
göstermeyi (split-view) yakalıyor mu?

Sunucu başlatmadan, defteri ve tanıkları doğrudan bellekte kullanırız.
"""

from datetime import datetime, timezone

import pytest

from ledger.ledger import Ledger
from ledger.signing import load_or_create_key, sign
from witness.witness import Witness, WitnessError, is_witnessed


class FakeLogOperator:
    """Defter sunucusunun yaptığını yapar: imzalı kontrol noktası, kanıt."""

    def __init__(self, tmp_path, name="log"):
        self.ledger = Ledger()
        self.key = load_or_create_key(tmp_path / f"{name}.key")
        self.public_key = self.key.verify_key.encode().hex()

    def add(self, n, prefix="kayit"):
        start = self.ledger.size
        for i in range(start, start + n):
            self.ledger.append({"event": f"{prefix}-{i}"})

    def checkpoint(self):
        cp = self.ledger.checkpoint().to_dict()
        cp["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cp["signature"] = sign(self.key, cp)
        return cp

    def proof(self, old, new):
        return [h.hex() for h in self.ledger.consistency_proof(old, new)]


def make_witness(tmp_path, name, log):
    return Witness(name, tmp_path / f"{name}.key", tmp_path / f"{name}.json", log.public_key)


def test_honest_growth_is_cosigned(tmp_path):
    log = FakeLogOperator(tmp_path)
    w = make_witness(tmp_path, "tanik-1", log)
    log.add(10)
    w.cosign(log.checkpoint(), log.proof)
    log.add(25)
    cosig = w.cosign(log.checkpoint(), log.proof)
    assert cosig["size"] == 35


def test_deleted_entry_is_detected(tmp_path):
    """Yönetici 10 kayıtlık defterden bir kaydı silip yerine yeni kayıtlar
    ekliyor. Tanık eski kökü hatırladığı için tutarlılık kanıtı tutmuyor."""
    honest = FakeLogOperator(tmp_path)
    w = make_witness(tmp_path, "tanik-1", honest)
    honest.add(10)
    w.cosign(honest.checkpoint(), honest.proof)

    forged = FakeLogOperator(tmp_path)           # Aynı anahtar: aynı defter işletmecisi
    for i in range(10):
        if i != 4:                                # 4 numaralı kayıt silindi
            forged.ledger.append({"event": f"kayit-{i}"})
    forged.add(10, prefix="yeni")
    with pytest.raises(WitnessError) as e:
        w.cosign(forged.checkpoint(), forged.proof)
    assert e.value.reason == "inconsistent"


def test_rollback_is_detected(tmp_path):
    log = FakeLogOperator(tmp_path)
    w = make_witness(tmp_path, "tanik-1", log)
    log.add(20)
    w.cosign(log.checkpoint(), log.proof)
    shorter = FakeLogOperator(tmp_path)
    shorter.add(15)                               # Son 5 kayıt yok edilmiş
    with pytest.raises(WitnessError) as e:
        w.cosign(shorter.checkpoint(), shorter.proof)
    assert e.value.reason == "rollback"


def test_checkpoint_not_signed_by_log_is_rejected(tmp_path):
    log = FakeLogOperator(tmp_path)
    impostor = FakeLogOperator(tmp_path, name="sahte")
    w = make_witness(tmp_path, "tanik-1", log)
    impostor.add(5)
    with pytest.raises(WitnessError) as e:
        w.cosign(impostor.checkpoint(), impostor.proof)
    assert e.value.reason == "bad_signature"


def test_witness_remembers_after_restart(tmp_path):
    log = FakeLogOperator(tmp_path)
    w = make_witness(tmp_path, "tanik-1", log)
    log.add(8)
    w.cosign(log.checkpoint(), log.proof)
    w2 = make_witness(tmp_path, "tanik-1", log)   # Tanık yeniden başlatıldı
    assert w2.state["size"] == 8


def test_split_view_does_not_reach_quorum(tmp_path):
    """Defter, tanık-1 ve tanık-2'ye dürüst defteri, tanık-3'e ise kaydı
    silinmiş bir kopyayı gösteriyor. Sahte kopya sadece 1 imza toplayabilir;
    3'te 2 kuralıyla kabul edilmez."""
    honest = FakeLogOperator(tmp_path)
    honest.add(12)
    fork = FakeLogOperator(tmp_path)              # Aynı işletmeci, farklı içerik
    for i in range(12):
        fork.ledger.append({"event": "sahte" if i == 7 else f"kayit-{i}"})

    ws = [make_witness(tmp_path, f"tanik-{i}", honest) for i in (1, 2, 3)]
    keys = {w.name: w.public_key for w in ws}
    honest_cp, fork_cp = honest.checkpoint(), fork.checkpoint()
    cosigs = [ws[0].cosign(honest_cp, honest.proof),
              ws[1].cosign(honest_cp, honest.proof),
              ws[2].cosign(fork_cp, fork.proof)]

    assert is_witnessed(honest_cp["size"], honest_cp["root"], cosigs, keys, quorum=2)
    assert not is_witnessed(fork_cp["size"], fork_cp["root"], cosigs, keys, quorum=2)


def test_forged_cosignature_is_not_counted(tmp_path):
    log = FakeLogOperator(tmp_path)
    log.add(5)
    ws = [make_witness(tmp_path, f"tanik-{i}", log) for i in (1, 2)]
    keys = {w.name: w.public_key for w in ws}
    cp = log.checkpoint()
    real = ws[0].cosign(cp, log.proof)
    fake = dict(real, witness="tanik-2")          # tanık-1'in imzasını tanık-2 gibi göster
    assert not is_witnessed(cp["size"], cp["root"], [real, fake], keys, quorum=2)


def test_latest_cosignature_survives_restart(tmp_path):
    """Tanık yeniden başlatılınca son eş imzasını hâlâ verebilmeli
    (blokzincire çapalama bu imzayı kullanır)."""
    log = FakeLogOperator(tmp_path)
    w = make_witness(tmp_path, "tanik-1", log)
    log.add(6)
    cosig = w.cosign(log.checkpoint(), log.proof)
    w2 = make_witness(tmp_path, "tanik-1", log)
    assert w2.latest_cosignature == cosig


def test_witness_server_reports_last_rejection(tmp_path, monkeypatch):
    """Tanık ekranı, tur başka yerden başlatılsa bile reddi görebilmeli."""
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setenv("KIMBAKTI_LOG_DB", str(tmp_path / "log.db"))
    monkeypatch.setenv("KIMBAKTI_LOG_KEY", str(tmp_path / "log.key"))
    monkeypatch.setenv("WITNESS_KEY", str(tmp_path / "w.key"))
    monkeypatch.setenv("WITNESS_STATE", str(tmp_path / "w.json"))
    import ledger.server
    import witness.server
    log = TestClient(importlib.reload(ledger.server).app)
    ws = importlib.reload(witness.server)


    class NoTimeout:                       # TestClient 'timeout' parametresini sevmiyor
        def get(self, url, **kw):
            kw.pop("timeout", None)
            return log.get(url, **kw)
    ws._http = NoTimeout()
    ws.LOG_URL = ""
    for i in range(5):
        log.post("/entries", json={"n": i})
    client = TestClient(ws.app)
    assert client.post("/update").status_code == 200
    assert client.get("/status").json()["last_error"] is None
    # Tanık eski bir duruma geri sarılmış bir defter görsün (rollback)
    ws.witness().state = {"size": 99, "root": "00" * 32}
    assert client.post("/update").status_code == 409
    assert client.get("/status").json()["last_error"]["reason"] == "rollback"
