"""
KimBaktı - Adım 3 demosu: defter, kurcalamayı merkezi veritabanından farklı
olarak nasıl görünür kılıyor?

  1. access_events.csv'deki erişimler hem deftere hem de sıradan bir
     "log tablosuna" (bugünkü kurumların yaptığı gibi) yazılır.
  2. Defterin kökü yayımlanır.
  3. Bir yönetici, toplu çekme yapan hesabın kayıtlarını İKİ yerden de siler.
  4. Sıradan log tablosu bunu fark etmez. Defterin kökü ise yayımlanan kökle
     artık uyuşmaz.

Çalıştırma:  python ledger/demo.py
"""

import csv
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ledger.ledger import Ledger   # noqa: E402

DATA = Path(__file__).parent.parent / "data" / "access_events.csv"
FIELDS = ["event_id", "timestamp", "staff_id", "tckn", "hospital",
          "category", "purpose", "source_ip"]   # "label" deftere yazılmaz


def main():
    tmp = Path(tempfile.mkdtemp())
    with open(DATA, encoding="utf-8") as f:
        events = [{k: e[k] for k in FIELDS} for e in csv.DictReader(f)]

    # Bugünkü yöntem: kurumun kendi log tablosu
    log = sqlite3.connect(tmp / "central_log.db")
    log.execute("CREATE TABLE log (event_id TEXT, staff_id TEXT, tckn TEXT, timestamp TEXT)")
    log.executemany("INSERT INTO log VALUES (?, ?, ?, ?)",
                    [(e["event_id"], e["staff_id"], e["tckn"], e["timestamp"]) for e in events])
    log.commit()

    # Bizim yöntem: Merkle defteri
    led = Ledger(tmp / "ledger.db")
    for e in events:
        led.append(e)
    published = led.checkpoint()
    print(f"Deftere {published.size} erişim yazıldı.")
    print(f"Yayımlanan kök: {published.root.hex()[:32]}...")

    # Yönetici, S017'nin gece (00:00-06:00) yaptığı toplu çekmenin izini siliyor;
    # gündüz yaptığı normal işlere dokunmuyor ki dikkat çekmesin.
    victim = "S017"

    def is_trace(staff_id, timestamp):
        return staff_id == victim and int(timestamp[11:13]) < 6

    traces = [e["event_id"] for e in events if is_trace(e["staff_id"], e["timestamp"])]
    log.executemany("DELETE FROM log WHERE event_id = ?", [(t,) for t in traces])
    log.commit()
    led.close()

    db = sqlite3.connect(tmp / "ledger.db")
    rows = db.execute("SELECT data FROM entries ORDER BY idx").fetchall()
    keep = [d for (d,) in rows
            if not is_trace(json.loads(d)["staff_id"], json.loads(d)["timestamp"])]
    db.execute("DELETE FROM entries")
    db.executemany("INSERT INTO entries (idx, data) VALUES (?, ?)", list(enumerate(keep)))
    db.commit()
    db.close()

    print(f"\nYönetici {victim} hesabının gece yaptığı {len(traces)} erişimi sildi.")
    print("Merkezi log tablosu: hiçbir uyarı yok, silme iz bırakmadı.")

    tampered = Ledger(tmp / "ledger.db")
    now = tampered.checkpoint()
    print(f"Defterin şimdiki kökü: {now.root.hex()[:32]}... (boyut {now.size})")
    if now.root != published.root:
        print("SONUÇ: Kök, yayımlanan kökle UYUŞMUYOR -> kurcalama tespit edildi.")
    else:
        print("SONUÇ: Kök aynı (beklenmiyordu!)")


if __name__ == "__main__":
    main()
