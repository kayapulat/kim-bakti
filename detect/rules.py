"""
KimBaktı - Adım 7: Kural tabanlı şüpheli erişim tespiti

Defter "kim kime baktı" sorusunu kurcalanamaz şekilde kaydeder. Bu modül
bir adım öteye gider: kayıtlara bakıp KÖTÜYE KULLANIM şüphesi taşıyanları
işaretler. Makine öğrenmesi yok; her kural tek cümleyle açıklanabilir.
Bu bilinçli bir seçim: alarmı alan hastane yöneticisi ya da KVKK sorumlusu
"neden alarm verdi?" sorusuna net bir cevap görmeli.

Tehdit -> kural eşlemesi:
  Panel için toplu veri çekme  -> TUZAK, TOPLU, MESAI_DISI
  Şifre paylaşımı / çalınması  -> YABANCI_ADRES
  Merak (ünlü, komşu, akraba)  -> ILISKISIZ
"""

import ipaddress
from collections import defaultdict, deque
from datetime import datetime, timedelta

HOSPITAL_NET = ipaddress.ip_network("10.0.0.0/8")   # Hastanelerin iç ağı
WORK_START, WORK_END = 7, 20                         # Mesai penceresi (saat)
BULK_WINDOW = timedelta(hours=1)
BULK_LIMIT = 30                                      # 1 saatte en fazla farklı kişi

SEVERITY_ORDER = ["YOK", "DÜŞÜK", "ORTA", "YÜKSEK", "KRİTİK"]

# kural: (seviye, puan, açıklama)
RULES = {
    "TUZAK":         ("KRİTİK", 100, "Tuzak kimliğe erişim (gerçek hasta değil; ona ancak veri toplayan biri bakar)"),
    "TOPLU":         ("YÜKSEK",  50, f"1 saat içinde {BULK_LIMIT}'dan fazla farklı kişiye erişim"),
    "YABANCI_ADRES": ("YÜKSEK",  40, "Hastane ağı dışından erişim (şifre paylaşımı ya da çalınması)"),
    "ILISKISIZ":     ("ORTA",    20, "O gün o hastanede randevusu olmayan birine erişim (merak)"),
    "MESAI_DISI":    ("DÜŞÜK",   10, f"Mesai dışı erişim ({WORK_END}:00-0{WORK_START}:00)"),
}


def _ts(e):
    return datetime.fromisoformat(e["timestamp"])


def detect(entries, decoy_subjects, care):
    """entries: [(index, kayıt_dict)]; decoy_subjects: tuzakların takma adları;
    care: {(takma_ad, hastane, 'YYYY-AA-GG')} meşru bakım ilişkileri (randevular).
    Döner: alarm listesi [{index, rule, staff_id, subject, timestamp}]"""
    alerts = []

    def add(i, e, rule):
        alerts.append({"index": i, "rule": rule, "staff_id": e["staff_id"],
                       "subject": e["subject"], "timestamp": e["timestamp"]})

    # Kayıt kayıt bakılan kurallar
    for i, e in entries:
        t = _ts(e)
        if e["subject"] in decoy_subjects:
            add(i, e, "TUZAK")
        try:
            outside = ipaddress.ip_address(e["source_ip"]) not in HOSPITAL_NET
        except ValueError:
            outside = True
        if outside:
            add(i, e, "YABANCI_ADRES")
        if (e["subject"], e["hospital"], t.date().isoformat()) not in care:
            add(i, e, "ILISKISIZ")
        if not (WORK_START <= t.hour < WORK_END):
            add(i, e, "MESAI_DISI")

    # TOPLU: her personel için kayan 1 saatlik pencerede farklı kişi sayısı
    by_staff = defaultdict(list)
    for i, e in entries:
        by_staff[e["staff_id"]].append((_ts(e), i, e))
    for rows in by_staff.values():
        rows.sort(key=lambda r: r[0])
        window, counts = deque(), defaultdict(int)
        for t, i, e in rows:
            window.append((t, e["subject"]))
            counts[e["subject"]] += 1
            while window[0][0] < t - BULK_WINDOW:
                _, old = window.popleft()
                counts[old] -= 1
                if counts[old] == 0:
                    del counts[old]
            if len(counts) > BULK_LIMIT:
                add(i, e, "TOPLU")
    alerts.sort(key=lambda a: (a["index"], a["rule"]))
    return alerts


def staff_risk(entries, alerts):
    """Personel başına risk tablosu. Puan = tetiklenen FARKLI kuralların puan
    toplamı (aynı kural 300 kez tetiklense de bir kez sayılır); seviye = en
    ağır kuralın seviyesi."""
    n_access = defaultdict(int)
    for _, e in entries:
        n_access[e["staff_id"]] += 1
    hits = defaultdict(lambda: defaultdict(int))
    for a in alerts:
        hits[a["staff_id"]][a["rule"]] += 1
    table = []
    for staff, n in n_access.items():
        rules = dict(hits.get(staff, {}))
        score = sum(RULES[r][1] for r in rules)
        level = max((RULES[r][0] for r in rules), key=SEVERITY_ORDER.index, default="YOK")
        table.append({"staff_id": staff, "accesses": n, "rules": rules,
                      "score": score, "level": level})
    table.sort(key=lambda r: (-r["score"], r["staff_id"]))
    return table
