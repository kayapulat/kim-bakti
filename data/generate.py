"""
KimBaktı - Adım 2: Sahte hastane verisi üreteci

Gerçek kişisel veri KULLANILMAZ. Bu betik, gerçeğe benzeyen ama tamamen
uydurma bir hastane dünyası üretir:

  patients.csv        Hastalar (aralarında tuzak kimlikler de var)
  staff.csv           Personel (doktor, hemşire, sekreter)
  appointments.csv    Randevular (meşru bakım ilişkileri)
  access_events.csv   Personelin hasta dosyalarına yaptığı erişimler
  decoys.json         Hangi hastaların tuzak olduğu (sadece denetçi bilir)

Erişimlerin çoğu meşrudur. İçine bilerek üç kötüye kullanım senaryosu
eklenir; "label" sütunu her erişimin gerçek türünü tutar. Bu sütunu
sistemimiz görmez, sadece deneylerde başarıyı ölçmek için kullanırız.

Çalıştırma:  python data/generate.py
"""

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42                  # Aynı tohum = her çalıştırmada aynı veri
N_PATIENTS = 1000          # Gerçek (sahte ama "normal") hasta sayısı
N_DECOYS = 10              # Tuzak kimlik sayısı
N_DAYS = 30                # Simülasyon süresi (gün)
START = datetime(2026, 11, 1)
OUT = Path(__file__).parent

HOSPITALS = ["Hastane-A", "Hastane-B"]
CATEGORIES = ["lab", "imaging", "prescription", "demographics"]
DISTRICTS = ["Menteşe", "Bodrum", "Fethiye", "Marmaris", "Milas"]
FIRST_NAMES = ["Ayşe", "Mehmet", "Fatma", "Ali", "Zeynep", "Mustafa", "Elif",
               "Ahmet", "Emine", "Hüseyin", "Merve", "Can", "Selin", "Burak",
               "Deniz", "Ece", "Emre", "Gizem", "Kerem", "Derya"]
SURNAMES = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Yıldız", "Aydın",
            "Öztürk", "Arslan", "Doğan", "Kılıç", "Aslan", "Koç", "Kurt",
            "Özdemir", "Polat", "Erdoğan", "Güneş", "Bulut", "Tekin"]


# ---------------------------------------------------------------------------
# T.C. kimlik numarası
# ---------------------------------------------------------------------------
def make_tckn(rng: random.Random) -> str:
    """Kontrol haneleri doğru, rastgele (sahte) bir T.C. kimlik numarası üretir.

    Kural: 11 hane, ilk hane 0 olamaz.
      10. hane = ((1.+3.+5.+7.+9. haneler) * 7 - (2.+4.+6.+8. haneler)) mod 10
      11. hane = (ilk 10 hanenin toplamı) mod 10
    Bu yüzden geçerli numara sayısı sadece 9 * 10^8 = 900 milyon.
    """
    d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    d11 = (sum(d) + d10) % 10
    return "".join(map(str, d + [d10, d11]))


def is_valid_tckn(tckn: str) -> bool:
    """Bir numaranın kontrol hanelerini doğrular."""
    if len(tckn) != 11 or not tckn.isdigit() or tckn[0] == "0":
        return False
    d = list(map(int, tckn))
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    d11 = (sum(d[:10])) % 10
    return d[9] == d10 and d[10] == d11


# ---------------------------------------------------------------------------
# Kişiler
# ---------------------------------------------------------------------------
def make_patients(rng):
    patients, seen = [], set()
    total = N_PATIENTS + N_DECOYS
    while len(patients) < total:
        tckn = make_tckn(rng)
        if tckn in seen:
            continue
        seen.add(tckn)
        patients.append({
            "tckn": tckn,
            "first_name": rng.choice(FIRST_NAMES),
            "last_name": rng.choice(SURNAMES),
            "district": rng.choice(DISTRICTS),
            "hospital": rng.choice(HOSPITALS),
            "is_celebrity": 0,
        })
    # Birkaç "tanınmış kişi": merak kaynaklı bakmanın tipik hedefi
    for p in rng.sample(patients[:N_PATIENTS], 5):
        p["is_celebrity"] = 1
    # Son N_DECOYS kişi tuzak. Dosyada sıradan hastalardan farkları yok;
    # sırayı karıştırıyoruz ki konumlarından anlaşılmasın.
    decoys = [p["tckn"] for p in patients[N_PATIENTS:]]
    rng.shuffle(patients)
    return patients, decoys


def make_staff(rng):
    roles = ["doctor"] * 8 + ["nurse"] * 8 + ["secretary"] * 4
    staff = []
    for i, role in enumerate(roles, start=1):
        staff.append({
            "staff_id": f"S{i:03d}",
            "role": role,
            "first_name": rng.choice(FIRST_NAMES),
            "last_name": rng.choice(SURNAMES),
            "district": rng.choice(DISTRICTS),
            "hospital": HOSPITALS[i % 2],
            "home_ip": f"10.{i % 2}.0.{i}",   # Personelin normal bağlandığı adres
        })
    return staff


# ---------------------------------------------------------------------------
# Meşru erişimler: her erişimin arkasında bir randevu var
# ---------------------------------------------------------------------------
def work_time(rng, day):
    """Mesai içinde (08:00-17:00) rastgele bir an."""
    return START + timedelta(days=day, hours=rng.randint(8, 16),
                             minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))


def make_appointments_and_legit_events(rng, patients, decoys, staff):
    decoy_set = set(decoys)
    real = [p for p in patients if p["tckn"] not in decoy_set]   # Tuzaklara randevu yok!
    by_hosp = {h: [s for s in staff if s["hospital"] == h] for h in HOSPITALS}

    appointments, events = [], []
    for appt_no in range(1, 3001):
        p = rng.choice(real)
        team = by_hosp[p["hospital"]]
        doctor = rng.choice([s for s in team if s["role"] == "doctor"])
        nurse = rng.choice([s for s in team if s["role"] == "nurse"])
        secretary = rng.choice([s for s in team if s["role"] == "secretary"])
        day = rng.randrange(N_DAYS)
        t = work_time(rng, day)
        appt_id = f"A{appt_no:05d}"
        appointments.append({"appointment_id": appt_id, "tckn": p["tckn"],
                             "doctor_id": doctor["staff_id"], "hospital": p["hospital"],
                             "date": t.date().isoformat()})

        # Randevu günü: sekreter kayıt açar, hemşire ve doktor dosyaya bakar
        visits = [(secretary, "demographics", "registration", t),
                  (nurse, rng.choice(CATEGORIES), "treatment", t + timedelta(minutes=rng.randint(5, 30))),
                  (doctor, rng.choice(CATEGORIES), "treatment", t + timedelta(minutes=rng.randint(15, 60)))]
        for s, cat, purpose, ts in visits:
            events.append(dict(timestamp=ts, staff_id=s["staff_id"], tckn=p["tckn"],
                               hospital=p["hospital"], category=cat, purpose=purpose,
                               source_ip=s["home_ip"], label="legit"))
    return appointments, events


# ---------------------------------------------------------------------------
# Kötüye kullanım senaryoları
# ---------------------------------------------------------------------------
def inject_curiosity(rng, patients, staff, decoys):
    """Senaryo 1, merak: personel ünlülere, komşularına ya da aynı soyadlı
    kişilere tedavi ilişkisi olmadan bakar. Az sayıda, mesai içinde."""
    decoy_set = set(decoys)
    events = []
    for s in rng.sample(staff, 4):
        targets = [p for p in patients if p["tckn"] not in decoy_set and (
            p["is_celebrity"] or p["district"] == s["district"] or p["last_name"] == s["last_name"])]
        for p in rng.sample(targets, min(6, len(targets))):
            events.append(dict(timestamp=work_time(rng, rng.randrange(N_DAYS)),
                               staff_id=s["staff_id"], tckn=p["tckn"], hospital=s["hospital"],
                               category=rng.choice(CATEGORIES), purpose="treatment",
                               source_ip=s["home_ip"], label="curiosity"))
    return events


def inject_bulk_scraping(rng, patients, staff):
    """Senaryo 2, panel için toplu veri çekme: tek bir hesap gece 02:00-04:00
    arasında yüzlerce ilgisiz kişiye bakar. Rastgele çektiği için tuzak
    kimliklere de denk gelir; bu, sızıntının kaynağını ele verir."""
    s = rng.choice([x for x in staff if x["role"] == "secretary"])
    night = START + timedelta(days=rng.randrange(N_DAYS), hours=2)
    events = []
    for i, p in enumerate(rng.sample(patients, 300)):     # Tuzaklar dahil herkesten
        events.append(dict(timestamp=night + timedelta(seconds=20 * i),
                           staff_id=s["staff_id"], tckn=p["tckn"], hospital=s["hospital"],
                           category="demographics", purpose="registration",
                           source_ip=s["home_ip"], label="bulk"))
    return events, s["staff_id"]


def inject_credential_sharing(rng, patients, staff, appointments):
    """Senaryo 3, paylaşılan/çalınan şifre: bir doktorun hesabı, kendi
    oturumu açıkken başka bir adresten kullanılır. Bakılan kişiler kendi
    hastaları gibi görünür, bu yüzden sadece adres ve zaman ele verir."""
    s = rng.choice([x for x in staff if x["role"] == "doctor"])
    own = [a for a in appointments if a["doctor_id"] == s["staff_id"]]
    events = []
    for a in rng.sample(own, 15):
        t = datetime.fromisoformat(a["date"]) + timedelta(hours=rng.randint(9, 15),
                                                          minutes=rng.randint(0, 59))
        events.append(dict(timestamp=t, staff_id=s["staff_id"], tckn=a["tckn"],
                           hospital=s["hospital"], category="lab", purpose="treatment",
                           source_ip="185.77.12.9", label="credential"))   # Dış, yabancı adres
    return events, s["staff_id"]


# ---------------------------------------------------------------------------
def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main():
    rng = random.Random(SEED)
    patients, decoys = make_patients(rng)
    staff = make_staff(rng)
    appointments, events = make_appointments_and_legit_events(rng, patients, decoys, staff)

    events += inject_curiosity(rng, patients, staff, decoys)
    bulk, bulk_staff = inject_bulk_scraping(rng, patients, staff)
    events += bulk
    cred, cred_staff = inject_credential_sharing(rng, patients, staff, appointments)
    events += cred

    events.sort(key=lambda e: e["timestamp"])
    for i, e in enumerate(events, start=1):
        e["event_id"] = f"E{i:06d}"
        e["timestamp"] = e["timestamp"].isoformat()

    write_csv(OUT / "patients.csv", patients, list(patients[0]))
    write_csv(OUT / "staff.csv", staff, list(staff[0]))
    write_csv(OUT / "appointments.csv", appointments, list(appointments[0]))
    write_csv(OUT / "access_events.csv", events,
              ["event_id", "timestamp", "staff_id", "tckn", "hospital",
               "category", "purpose", "source_ip", "label"])
    (OUT / "decoys.json").write_text(json.dumps(decoys, indent=2), encoding="utf-8")

    # Özet
    counts = {}
    for e in events:
        counts[e["label"]] = counts.get(e["label"], 0) + 1
    decoy_hits = sum(1 for e in events if e["tckn"] in set(decoys))
    print(f"Hasta: {len(patients)} (tuzak: {len(decoys)})  Personel: {len(staff)}  "
          f"Randevu: {len(appointments)}  Erişim: {len(events)}")
    print("Erişim türleri:", counts)
    print(f"Toplu çekme yapan hesap: {bulk_staff}   Şifresi paylaşılan hesap: {cred_staff}")
    print(f"Tuzak kimliklere yapılan erişim sayısı: {decoy_hits}")


if __name__ == "__main__":
    main()
