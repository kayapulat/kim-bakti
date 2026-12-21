"""
KimBaktı - Adım 3: Sadece eklenebilir defter (append-only ledger)

Kayıtları bir SQLite dosyasında saklar ve üzerinde Merkle ağacını tutar.

Önemli: Defterin kendisi kurcalamayı ENGELLEMEZ. Dosyaya erişimi olan biri
(örneğin bir yönetici) SQLite dosyasını açıp bir satırı silebilir. Defterin
yaptığı şey kurcalamayı GÖRÜNÜR kılmaktır: daha önce yayımlanmış (ve
Adım 5'te tanıklarca imzalanmış) bir kök, kurcalanmış defterle artık
uyuşmaz. Merkezi bir veritabanından farkımız tam olarak bu.
"""

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List, Union

from ledger.merkle import MerkleTree, leaf_hash


@dataclass(frozen=True)
class Checkpoint:
    """Defterin belirli bir andaki mührü: kaç kayıt var ve kökü ne."""
    size: int
    root: bytes

    def to_dict(self):
        return {"size": self.size, "root": self.root.hex()}


class Ledger:
    def __init__(self, path: Union[str, Path] = ":memory:"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS entries "
                        "(idx INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        self.db.commit()
        # Ağacı diskteki kayıtlardan yeniden kur
        rows = self.db.execute("SELECT data FROM entries ORDER BY idx").fetchall()
        self.tree = MerkleTree([leaf_hash(r[0]) for r in rows])

    # --- Yazma: sadece ekleme var, silme/güncelleme fonksiyonu YOK -------
    def append(self, entry: Union[bytes, dict]) -> int:
        """Kaydı defterin sonuna ekler, kayıt numarasını döndürür."""
        data = entry if isinstance(entry, bytes) else json.dumps(
            entry, sort_keys=True, ensure_ascii=False).encode("utf-8")
        idx = len(self.tree.leaves)
        self.db.execute("INSERT INTO entries (idx, data) VALUES (?, ?)", (idx, data))
        self.db.commit()
        self.tree.append_leaf(leaf_hash(data))
        return idx

    # --- Okuma ---------------------------------------------------------
    @property
    def size(self) -> int:
        return len(self.tree.leaves)

    def get(self, idx: int) -> bytes:
        row = self.db.execute("SELECT data FROM entries WHERE idx = ?", (idx,)).fetchone()
        if row is None:
            raise KeyError(idx)
        return row[0]

    def checkpoint(self) -> Checkpoint:
        return Checkpoint(self.size, self.tree.root())

    def inclusion_proof(self, idx: int, size: int = None) -> List[bytes]:
        return self.tree.inclusion_proof(idx, size)

    def consistency_proof(self, old_size: int, new_size: int = None) -> List[bytes]:
        return self.tree.consistency_proof(old_size, new_size)

    def close(self):
        self.db.close()
