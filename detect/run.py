"""
KimBaktı - Adım 7: Denetçi (hastane KVKK sorumlusu) çalıştırması

1. Defter sunucusundan imzalı kontrol noktasını alır, imzayı doğrular.
2. Defterin TAMAMINI indirir ve Merkle kökünü kendisi yeniden hesaplar.
   Kök tutmazsa defter denetçiye eksik ya da farklı kayıt göstermiş demektir:
   analiz yapılmaz.
3. Kuralları uygular, personel risk tablosunu ve alarmları yazar
   (alerts.json; vatandaş sayfası Adım 8'de bunu kullanacak).
4. --degerlendir ile: sonuçları verideki gerçek etiketlerle karşılaştırır
   (etiketleri sistem görmez; sadece başarıyı ölçmek için).

Çalıştırma (defter sunucusu açıkken):
    python detect/run.py
    python detect/run.py --degerlendir
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from detect.rules import RULES, detect, staff_risk  # noqa: E402
from ledger.merkle import MerkleTree, leaf_hash  # noqa: E402
from ledger.signing import verify  # noqa: E402
from privacy.pseudonym import load_or_create_secret, pseudonym  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


def load_csv(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fetch_verified_log(log_url):
    s = requests.Session()
    pk = s.get(f"{log_url}/public-key", timeout=5).json()["public_key"]
    cp = s.get(f"{log_url}/checkpoint", timeout=5).json()
    body = {k: v for k, v in cp.items() if k != "signature"}
    if not verify(pk, body, cp["signature"]):
        sys.exit("HATA: kontrol noktasının imzası geçersiz")
    raw = []
    while len(raw) < cp["size"]:
        r = s.get(f"{log_url}/entries", params={"start": len(raw), "limit": 5000}, timeout=30).json()
        if not r["entries"]:
            break
        raw += r["entries"]
    raw = raw[: cp["size"]]
    root = MerkleTree([leaf_hash(d.encode("utf-8")) for d in raw]).root(cp["size"]).hex()
    if root != cp["root"]:
        sys.exit("HATA: indirilen kayıtların kökü kontrol noktasıyla AYNI DEĞİL. "
                 "Defter denetçiye farklı kayıt gösteriyor; analiz yapılmadı.")
    print(f"Defter doğrulandı: {cp['size']} kayıt, kök {cp['root'][:16]}... (imza ve Merkle kökü tutuyor)")
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="http://127.0.0.1:8001")
    ap.add_argument("--out", default="alerts.json")
    ap.add_argument("--degerlendir", action="store_true")
    args = ap.parse_args()

    raw = fetch_verified_log(args.log)
    entries, skipped = [], 0
    for i, d in enumerate(raw):
        e = json.loads(d)
        if "subject" in e:
            entries.append((i, e))
        else:
            skipped += 1      # Adım 7 öncesi kayıtlar (açık T.C.) ya da biçimsiz kayıt
    if skipped:
        print(f"UYARI: {skipped} kayıtta takma ad yok (Adım 7 öncesi kayıt ya da sahte dolgu); bunlar analiz edilmedi.")

    # Bağlam: denetçinin bildiği şeyler (tuzak listesi ve randevu sistemi)
    secret = load_or_create_secret()
    decoys = {pseudonym(secret, t) for t in json.loads((DATA / "decoys.json").read_text(encoding="utf-8"))}
    care = {(pseudonym(secret, a["tckn"]), a["hospital"], a["date"]) for a in load_csv("appointments.csv")}
    staff = {s["staff_id"]: s for s in load_csv("staff.csv")}

    alerts = detect(entries, decoys, care)
    table = staff_risk(entries, alerts)

    print(f"\nKural tabanlı tespit: {len(alerts)} alarm\n")
    print(f"{'Personel':<9}{'Rol':<11}{'Erişim':>7}  {'Puan':>4}  {'Seviye':<8} Tetiklenen kurallar")
    for r in table:
        if not r["rules"]:
            continue
        rules = ", ".join(f"{k}×{v}" for k, v in sorted(r["rules"].items(), key=lambda kv: -RULES[kv[0]][1]))
        print(f"{r['staff_id']:<9}{staff.get(r['staff_id'], {}).get('role', '?'):<11}{r['accesses']:>7}  "
              f"{r['score']:>4}  {r['level']:<8} {rules}")
    clean = sum(1 for r in table if not r["rules"])
    print(f"(Alarmsız personel: {clean})")

    print("\nKurallar:")
    for k, (lvl, pts, desc) in RULES.items():
        print(f"  {k:<14}{lvl:<8}{pts:>4} puan  {desc}")

    Path(args.out).write_text(json.dumps({"alerts": alerts, "staff": table}, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"\nAlarmlar {args.out} dosyasına yazıldı.")

    if args.degerlendir:
        evaluate(entries, alerts, secret)


def evaluate(entries, alerts, secret):
    """Her defter kaydını CSV'deki gerçek etiketiyle eşleştirip ölçer."""
    labels = defaultdict(list)
    for e in load_csv("access_events.csv"):
        labels[(e["timestamp"], e["staff_id"], pseudonym(secret, e["tckn"]))].append(e["label"])
    flagged = defaultdict(set)
    for a in alerts:
        flagged[a["index"]].add(a["rule"])

    total, hit, by_rule = Counter(), Counter(), defaultdict(Counter)
    for i, e in entries:
        lst = labels.get((e["timestamp"], e["staff_id"], e["subject"]))
        label = lst.pop(0) if lst else "?"
        total[label] += 1
        if flagged.get(i):
            hit[label] += 1
            for r in flagged[i]:
                by_rule[label][r] += 1

    print("\nDeğerlendirme (gerçek etiketlere göre, kayıt bazında):")
    print(f"  {'Tür':<12}{'Kayıt':>6}{'İşaretlenen':>13}{'Oran':>8}   Kurallar")
    for label in ["bulk", "credential", "curiosity", "legit", "?"]:
        if not total[label]:
            continue
        rules = ", ".join(f"{k}×{v}" for k, v in by_rule[label].most_common())
        print(f"  {label:<12}{total[label]:>6}{hit[label]:>13}{hit[label] / total[label]:>8.1%}   {rules}")
    bad = sum(v for k, v in total.items() if k not in ("legit", "?"))
    bad_hit = sum(v for k, v in hit.items() if k not in ("legit", "?"))
    flagged_n = sum(hit.values())
    print(f"\n  Kötüye kullanım yakalama oranı (recall): {bad_hit}/{bad} = {bad_hit / max(bad, 1):.1%}")
    print(f"  İşaretlenenlerin doğruluk oranı (precision): {bad_hit}/{flagged_n} = {bad_hit / max(flagged_n, 1):.1%}")
    print(f"  Yanlış alarm: meşru {total['legit']} erişimden {hit['legit']} tanesi")

    results = Path(__file__).resolve().parent.parent / "experiments" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "tespit.json").write_text(json.dumps({
        "by_label": {k: {"total": total[k], "flagged": hit[k], "rules": dict(by_rule[k])} for k in total},
        "recall": bad_hit / max(bad, 1), "precision": bad_hit / max(flagged_n, 1),
        "false_positives": hit["legit"], "legit_total": total["legit"]}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"  Sonuç: {results / 'tespit.json'}")


if __name__ == "__main__":
    main()
