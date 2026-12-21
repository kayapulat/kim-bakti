"""
KimBaktı - Adım 5 saldırı simülasyonu: kötü niyetli yönetici

Defter sunucusu KAPALIYKEN çalıştırın. Yönetici, defter dosyasını (log.db)
doğrudan açıp S017 hesabının gece yaptığı toplu çekmenin izini siler.

  --pad N   Silmeden sonra N tane sahte "normal" kayıt ekler; defter eski
            boyutundan büyük görünsün ve şüphe çekmesin diye.

Çalıştırma:  python ledger/attack.py              (sadece sil)
             python ledger/attack.py --pad 400    (sil ve boşluğu doldur)
Sonra defter sunucusunu tekrar başlatıp  python witness/round.py  çalıştırın.
"""

import argparse
import json
import os
import sqlite3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.environ.get("KIMBAKTI_LOG_DB", "log.db"))
    ap.add_argument("--staff", default="S017")
    ap.add_argument("--pad", type=int, default=0)
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    rows = [r[0] for r in db.execute("SELECT data FROM entries ORDER BY idx")]

    def is_trace(d):
        e = json.loads(d)
        return e["staff_id"] == args.staff and int(e["timestamp"][11:13]) < 6

    keep = [d for d in rows if not is_trace(d)]
    keep += [json.dumps({"event_id": f"X{i:06d}", "staff_id": "S001", "note": "dolgu"}).encode()
             for i in range(args.pad)]
    db.execute("DELETE FROM entries")
    db.executemany("INSERT INTO entries (idx, data) VALUES (?, ?)", list(enumerate(keep)))
    db.commit()
    print(f"Yönetici {len(rows) - (len(keep) - args.pad)} kaydı sildi, {args.pad} sahte kayıt ekledi. "
          f"Defter boyutu: {len(rows)} -> {len(keep)}")


if __name__ == "__main__":
    main()
