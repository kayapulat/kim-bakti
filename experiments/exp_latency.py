"""
KimBaktı - Adım 9, Deney 3: "Önce kayıt, sonra veri" kuralının maliyeti

Aynı ağ geçidini iki şekilde çalıştırıp erişim başına süreyi ölçeriz:
  Temel (deftersiz):  hasta verisi doğrudan döner, hiçbir şey kaydedilmez.
  KimBaktı:           erişim deftere yazılır, imzalı fiş alınıp doğrulanır,
                      ancak sonra veri döner.
Ayrıca süreyi parçalarına ayırırız: deftere ekleme (SQLite + Merkle),
fiş imzalama (Ed25519), fiş doğrulama.

Her şey tek süreçte ölçülür (ağ gecikmesi yok). Gerçek HTTP ile ölçüm için
gateway/replay.py'nin yazdığı süreye bakın (Adım 4: ortalama ~4 ms).

Çalıştırma:  python experiments/exp_latency.py
"""

import csv
import importlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "experiments" / "results"
N = 2000


def stats(ms):
    ms = sorted(ms)
    return {"mean": round(statistics.mean(ms), 3), "median": round(statistics.median(ms), 3),
            "p95": round(ms[int(len(ms) * 0.95)], 3)}


def main():
    tmp = Path(tempfile.mkdtemp())
    os.environ.update(KIMBAKTI_LOG_DB=str(tmp / "log.db"), KIMBAKTI_LOG_KEY=str(tmp / "log.key"),
                      KIMBAKTI_PSEUDO_KEY=str(tmp / "p.key"))
    from fastapi.testclient import TestClient
    import privacy.pseudonym
    importlib.reload(privacy.pseudonym)
    import ledger.server
    import gateway.app as gw
    importlib.reload(ledger.server)
    importlib.reload(gw)

    with open(ROOT / "data" / "access_events.csv", encoding="utf-8") as f:
        events = list(csv.DictReader(f))[:N]
    bodies = [({k: e[k] for k in ("staff_id", "tckn", "category", "purpose", "timestamp")},
               {"X-Source-IP": e["source_ip"]}) for e in events]

    log_http = TestClient(ledger.server.app)
    real_log = gw.LogClient("", session=log_http)
    client = TestClient(gw.app)

    class NoLog(gw.LogClient):
        """Temel durum: deftere hiçbir şey yazılmaz, fiş kontrolü yapılmaz."""
        public_key = "-"

        def append(self, entry):
            return {}

    def run(mode):
        gw.app.state.log = real_log if mode == "kimbakti" else NoLog("")
        orig = gw.receipt_is_valid
        if mode == "temel":
            gw.receipt_is_valid = lambda *a: True
        times = []
        for body, headers in bodies:
            t0 = time.perf_counter()
            r = client.post("/access", json=body, headers=headers)
            times.append((time.perf_counter() - t0) * 1000)
            assert r.status_code == 200, r.text
        gw.receipt_is_valid = orig
        return times

    run("temel")                      # Isınma
    base = run("temel")
    kb = run("kimbakti")

    # Parçalar
    from ledger.ledger import Ledger
    from ledger.signing import load_or_create_key, sign, verify
    lg = Ledger(tmp / "parts.db")
    key = load_or_create_key(tmp / "k.key")
    pk = key.verify_key.encode().hex()
    entry = {"staff_id": "S001", "subject": "P" + "0" * 32, "timestamp": "2026-11-01T08:00:00"}
    t_append, t_sign, t_verify = [], [], []
    for i in range(N):
        entry["n"] = i
        t0 = time.perf_counter(); lg.append(entry); t_append.append((time.perf_counter() - t0) * 1000)
        rec = {"index": i, "leaf_hash": "00" * 32, "timestamp": "2026-11-01T08:00:00"}
        t0 = time.perf_counter(); s = sign(key, rec); t_sign.append((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter(); verify(pk, rec, s); t_verify.append((time.perf_counter() - t0) * 1000)

    res = {"n": N, "baseline_ms": stats(base), "kimbakti_ms": stats(kb),
           "parts_ms": {"ledger_append": stats(t_append), "sign": stats(t_sign), "verify": stats(t_verify)}}
    over = res["kimbakti_ms"]["median"] - res["baseline_ms"]["median"]
    res["overhead_median_ms"] = round(over, 3)

    print(f"{N} erişim, tek süreç (ağ gecikmesi hariç):\n")
    print(f"  {'':<28}{'ortalama':>10}{'medyan':>10}{'p95':>10}   (ms)")
    for name, k in [("Temel (deftersiz)", "baseline_ms"), ("KimBaktı (önce kayıt)", "kimbakti_ms")]:
        s = res[k]
        print(f"  {name:<28}{s['mean']:>10.2f}{s['median']:>10.2f}{s['p95']:>10.2f}")
    print(f"\n  Erişim başına ek maliyet (medyan): {over:.2f} ms")
    print("\n  Parçalar:")
    for name, k in [("Deftere ekleme (SQLite+Merkle)", "ledger_append"), ("Fiş imzalama (Ed25519)", "sign"),
                    ("Fiş doğrulama (Ed25519)", "verify")]:
        s = res["parts_ms"][k]
        print(f"    {name:<32}{s['mean']:>8.3f} ms ortalama, {s['median']:.3f} ms medyan")
    print("\n  Karşılaştırma için: bir insanın fark edebildiği gecikme ~100 ms.")

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "gecikme.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nSonuç: {RESULTS / 'gecikme.json'}")


if __name__ == "__main__":
    main()
