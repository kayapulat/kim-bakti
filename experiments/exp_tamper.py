"""
KimBaktı - Adım 9, Deney 1: Kurcalama tespiti ve ölçeklenebilirlik

Bölüm A, aynı saldırılar iki sisteme:
  (1) Merkezi erişim günlüğü: hastanenin kendi veritabanındaki sıradan bir tablo.
  (2) KimBaktı: Merkle defteri + bağımsız tanıklar (gerçek Witness sınıfı).
Kötü niyetli yönetici veritabanı dosyasına doğrudan erişebiliyor.

  S1  Toplu çekmenin izlerini sil (S017'nin gece kayıtları, 300 kayıt)
  S2  Sil ve boşluğu 400 sahte kayıtla doldur (defter büyümüş görünsün)
  S3  Tek bir kaydın personel numarasını değiştir (S017 -> S005)
  S4  Kontrol: hiçbir şeyi bozma, sadece yeni kayıt ekle

Bölüm B, kanıt boyutu ve doğrulama süresi, defter büyüdükçe:
  Dahil etme ve tutarlılık kanıtı kaç hash? Doğrulamak kaç mikro saniye?

Çalıştırma:  python experiments/exp_tamper.py
"""

import csv
import json
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ledger.ledger import Ledger  # noqa: E402
from ledger.merkle import MerkleTree, leaf_hash, verify_consistency, verify_inclusion  # noqa: E402
from ledger.signing import load_or_create_key, sign  # noqa: E402
from witness.witness import Witness, WitnessError  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "experiments" / "results"


def load_events():
    with open(ROOT / "data" / "access_events.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    # Deftere yazılacak hali (etiket ve T.C. numarası olmadan)
    return [{k: r[k] for k in ("event_id", "timestamp", "staff_id", "hospital", "category",
                                "purpose", "source_ip")} for r in rows]


def is_trace(e):
    return e.get("staff_id") == "S017" and int(e.get("timestamp", "T99")[11:13]) < 6


def tamper(rows, scenario):
    if scenario == "S1":
        return [r for r in rows if not is_trace(r)]
    if scenario == "S2":
        return [r for r in rows if not is_trace(r)] + [{"event_id": f"X{i}", "staff_id": "S001"} for i in range(400)]
    if scenario == "S3":
        out = [dict(r) for r in rows]
        i = next(i for i, r in enumerate(out) if is_trace(r))
        out[i]["staff_id"] = "S005"
        return out
    if scenario == "S4":
        return rows + [{"event_id": f"N{i}", "staff_id": "S001"} for i in range(50)]
    raise ValueError(scenario)


def central_db_detects(rows, tampered):
    """Merkezi tablo: elde karşılaştıracak bağımsız bir referans yok. Yönetici
    tabloyu değiştirince sistemin 'bir şey değişti' diyebileceği hiçbir mekanizma
    yoktur. Tek ipucu kayıt sayısının düşmesi; onu da dolgu kapatır (S2, S3)."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE access_log (data TEXT)")
    db.executemany("INSERT INTO access_log VALUES (?)", [(json.dumps(r),) for r in rows])
    db.execute("DELETE FROM access_log")
    db.executemany("INSERT INTO access_log VALUES (?)", [(json.dumps(r),) for r in tampered])
    # Sistemin bütünlük kontrolü: yok. Satır sayısı bile artmış olabilir.
    return False


def write_entries(db: Path, rows):
    """Kayıtları defter dosyasına TEK işlemde yazar (Ledger.append ile aynı biçim).
    Ledger.append her kaydı ayrı ayrı diske yazar; bu gerçek sistem için doğru
    ama Windows'ta 9339 ayrı yazma dakikalar sürer. Deneyin sonucunu değiştirmez."""
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS entries (idx INTEGER PRIMARY KEY, data BLOB NOT NULL)")
    con.execute("DELETE FROM entries")
    con.executemany("INSERT INTO entries (idx, data) VALUES (?, ?)",
                    [(i, json.dumps(r, sort_keys=True, ensure_ascii=False).encode("utf-8"))
                     for i, r in enumerate(rows)])
    con.commit()
    con.close()


def ledger_with_witnesses(rows, tampered, tmp: Path):
    """Gerçek defter ve 3 gerçek tanık. Tanıklar önce dürüst defteri görür,
    sonra yönetici dosyayı kurcalar, sonra tanıklar yeni kontrol noktasına bakar."""
    db = tmp / "log.db"
    key = load_or_create_key(tmp / "log.key")
    pk = key.verify_key.encode().hex()
    write_entries(db, rows)
    ledger = Ledger(db)

    def signed_cp(lg):
        cp = lg.checkpoint().to_dict()
        cp["timestamp"] = "2026-12-01T00:00:00+00:00"
        cp["signature"] = sign(key, cp)
        return cp

    witnesses = [Witness(f"tanik-{i}", tmp / f"w{i}.key", tmp / f"w{i}.json", pk) for i in (1, 2, 3)]
    for w in witnesses:
        w.cosign(signed_cp(ledger), lambda a, b: [h.hex() for h in ledger.consistency_proof(a, b)])
    ledger.close()

    # Yönetici, defter sunucusu kapalıyken dosyayı değiştirir
    write_entries(db, tampered)

    ledger = Ledger(db)
    cp = signed_cp(ledger)          # Defter (anahtarı elinde) kurcalanmış hali de imzalar
    reasons = []
    for w in witnesses:
        try:
            w.cosign(cp, lambda a, b: [h.hex() for h in ledger.consistency_proof(a, b)])
            reasons.append("imzaladı")
        except WitnessError as e:
            reasons.append(e.reason)
    ledger.close()
    signed = reasons.count("imzaladı")
    return signed < 2, reasons


def part_a():
    rows = load_events()
    names = {"S1": "İzleri sil (300 kayıt)", "S2": "Sil + 400 sahte kayıtla doldur",
             "S3": "Tek kaydı değiştir", "S4": "Kontrol: dürüst ekleme"}
    out = []
    print("Bölüm A: Kurcalama tespiti\n")
    print(f"  {'Senaryo':<34}{'Boyut':>14}  {'Merkezi tablo':<15}{'KimBaktı (tanıklar)':<22}Tanık cevapları")
    for s in ["S1", "S2", "S3", "S4"]:
        t = tamper(rows, s)
        with tempfile.TemporaryDirectory() as d:
            detected, reasons = ledger_with_witnesses(rows, t, Path(d))
        central = central_db_detects(rows, t)
        fmt = lambda x: "TESPİT" if x else "fark edilmedi"
        if s == "S4":
            fmt = lambda x: "yanlış alarm!" if x else "kabul (doğru)"
        print(f"  {s} {names[s]:<31}{len(rows):>6} -> {len(t):<6} {fmt(central):<15}{fmt(detected):<22}{', '.join(reasons)}", flush=True)
        out.append({"scenario": s, "name": names[s], "size_before": len(rows), "size_after": len(t),
                    "central_detected": central, "kimbakti_detected": detected, "witness_answers": reasons})
    return out


def part_b():
    print("\nBölüm B: Kanıt boyutu ve doğrulama süresi\n")
    print(f"  {'Defter boyutu':>14}{'Dahil etme kanıtı':>20}{'Doğrulama':>12}{'Tutarlılık kanıtı':>20}{'Doğrulama':>12}")
    out = []
    for n in [1_000, 10_000, 100_000, 1_000_000]:
        tree = MerkleTree([leaf_hash(i.to_bytes(8, "big")) for i in range(n)])
        root = tree.root(n)
        idx = [(n * k) // 50 for k in range(50)]
        proofs = [(i, tree.inclusion_proof(i, n)) for i in idx]
        t0 = time.perf_counter()
        for i, p in proofs:
            assert verify_inclusion(tree.leaves[i], i, n, p, root)
        inc_us = (time.perf_counter() - t0) / len(proofs) * 1e6
        old = n * 2 // 3 + 1
        cproof = tree.consistency_proof(old, n)
        old_root = tree.root(old)
        t0 = time.perf_counter()
        for _ in range(50):
            assert verify_consistency(old, n, old_root, root, cproof)
        con_us = (time.perf_counter() - t0) / 50 * 1e6
        inc_len = statistics.mean(len(p) for _, p in proofs)
        print(f"  {n:>14,}{inc_len:>12.1f} hash ({inc_len * 32 / 1024:.2f} KB){inc_us:>7.0f} µs"
              f"{len(cproof):>12} hash ({len(cproof) * 32 / 1024:.2f} KB){con_us:>7.0f} µs", flush=True)
        out.append({"size": n, "inclusion_hashes": round(inc_len, 1), "inclusion_verify_us": round(inc_us, 1),
                    "consistency_hashes": len(cproof), "consistency_verify_us": round(con_us, 1)})
    print("  Kanıt boyutu log2(n) ile büyür: defter 1000 kat büyüyünce kanıt sadece ~2 kat uzar.")
    return out


def main():
    a = part_a()
    b = part_b()
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "kurcalama.json").write_text(json.dumps({"tamper": a, "proofs": b}, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
    print(f"\nSonuç: {RESULTS / 'kurcalama.json'}")


if __name__ == "__main__":
    main()
