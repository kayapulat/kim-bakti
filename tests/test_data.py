"""Adım 2 testleri: üretilen veri beklediğimiz özelliklere sahip mi?

Çalıştırma:  python -m pytest tests -v
(Önce python data/generate.py ile veriyi üretin.)
"""

import csv
import json
import random
from pathlib import Path

from data.generate import is_valid_tckn, make_tckn

DATA = Path(__file__).parent.parent / "data"


def read(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_tckn_generator_produces_valid_numbers():
    rng = random.Random(1)
    assert all(is_valid_tckn(make_tckn(rng)) for _ in range(10_000))


def test_tckn_validator_rejects_wrong_checksum():
    assert not is_valid_tckn("12345678901")
    assert not is_valid_tckn("02345678900")   # İlk hane 0 olamaz


def test_all_patients_have_valid_unique_tckn():
    patients = read("patients.csv")
    tckns = [p["tckn"] for p in patients]
    assert all(is_valid_tckn(t) for t in tckns)
    assert len(tckns) == len(set(tckns))


def test_decoys_have_no_appointments():
    """Tuzak kimliklerin hiçbir meşru bakım ilişkisi olmamalı."""
    decoys = set(json.loads((DATA / "decoys.json").read_text(encoding="utf-8")))
    appointments = read("appointments.csv")
    assert not any(a["tckn"] in decoys for a in appointments)


def test_every_decoy_access_is_illegitimate():
    """Tuzak kimliğe yapılan her erişim kötüye kullanım olmalı."""
    decoys = set(json.loads((DATA / "decoys.json").read_text(encoding="utf-8")))
    events = read("access_events.csv")
    decoy_events = [e for e in events if e["tckn"] in decoys]
    assert decoy_events, "Toplu çekme senaryosu en az bir tuzağa denk gelmeli"
    assert all(e["label"] != "legit" for e in decoy_events)
