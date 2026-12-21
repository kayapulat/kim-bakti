"""Adım 3 testleri: Merkle defteri doğru çalışıyor ve kurcalamayı yakalıyor mu?

Çalıştırma:  python -m pytest tests -v
"""

import sqlite3

import pytest

from ledger.ledger import Ledger
from ledger.merkle import (MerkleTree, leaf_hash, verify_consistency,
                           verify_inclusion)


def make_tree(n):
    return MerkleTree([leaf_hash(f"kayit-{i}".encode()) for i in range(n)])


def test_root_changes_when_one_entry_changes():
    a = make_tree(100)
    b = make_tree(100)
    b.leaves[57] = leaf_hash(b"degistirilmis")
    assert a.root() != b.root()


@pytest.mark.parametrize("n", range(1, 40))
def test_inclusion_proof_for_every_entry(n):
    t = make_tree(n)
    root = t.root()
    for i in range(n):
        assert verify_inclusion(t.leaves[i], i, n, t.inclusion_proof(i), root)


def test_inclusion_proof_fails_for_wrong_entry():
    t = make_tree(20)
    proof = t.inclusion_proof(5)
    assert not verify_inclusion(leaf_hash(b"sahte"), 5, 20, proof, t.root())


@pytest.mark.parametrize("new", range(1, 34))
def test_consistency_proof_for_every_pair(new):
    t = make_tree(new)
    for old in range(1, new + 1):
        proof = t.consistency_proof(old, new)
        assert verify_consistency(old, new, t.root(old), t.root(new), proof)


def test_consistency_fails_if_history_rewritten():
    """Yönetici eski bir kaydı değiştirip yeni kayıt eklerse, eski kökle
    tutarlılık kanıtlanamamalı."""
    honest = make_tree(10)
    old_root = honest.root(10)
    forged = make_tree(15)
    forged.leaves[3] = leaf_hash(b"silinen kaydin yerine baska bir sey")
    forged._cache.clear()
    proof = forged.consistency_proof(10, 15)
    assert not verify_consistency(10, 15, old_root, forged.root(15), proof)


def test_ledger_persists_and_rebuilds(tmp_path):
    path = tmp_path / "ledger.db"
    led = Ledger(path)
    for i in range(50):
        led.append({"event_id": i, "staff": "S001"})
    cp = led.checkpoint()
    led.close()
    again = Ledger(path)
    assert again.checkpoint() == cp


def test_tampering_with_database_file_is_detected(tmp_path):
    """Senaryo: yönetici SQLite dosyasını açıp bir erişim kaydını siler
    (aynı numaraya başka bir kayıt koyar). Önceden yayımlanmış kök uyuşmaz."""
    path = tmp_path / "ledger.db"
    led = Ledger(path)
    for i in range(30):
        led.append({"event_id": i})
    published = led.checkpoint()          # Bu kök yayımlandı (Adım 5: tanıklar imzalayacak)
    led.close()

    db = sqlite3.connect(path)            # Yönetici defteri doğrudan kurcalıyor
    db.execute("UPDATE entries SET data = ? WHERE idx = 12", (b'{"event_id": 999}',))
    db.commit()
    db.close()

    tampered = Ledger(path)
    assert tampered.checkpoint().root != published.root
