"""Histórico de atendimento em SQLite."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from .mesa import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS visitas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mesa_id TEXT NOT NULL,
    mesa_nome TEXT NOT NULL,
    sentou_em REAL NOT NULL,
    atendida_em REAL,
    espera_s REAL,
    saiu_em REAL,
    alerta_max TEXT NOT NULL DEFAULT 'nenhum'
);
"""
_RANK = {"nenhum": 0, "amarelo": 1, "vermelho": 2}


class History:
    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._open: dict[str, int] = {}  # mesa_id -> id da visita aberta
        with self._lock:
            self._db.executescript(SCHEMA)
            # visitas que ficaram abertas por queda/encerramento são fechadas no startup
            self._db.execute("UPDATE visitas SET saiu_em = sentou_em WHERE saiu_em IS NULL")
            self._db.commit()

    def handle(self, ev: Event, wall_ts: float) -> None:
        with self._lock:
            vid = self._open.get(ev.table_id)
            if ev.kind == "seated":
                cur = self._db.execute(
                    "INSERT INTO visitas (mesa_id, mesa_nome, sentou_em) VALUES (?,?,?)",
                    (ev.table_id, ev.table_name, wall_ts - ev.wait_s))
                self._open[ev.table_id] = cur.lastrowid
            elif vid is None:
                return
            elif ev.kind == "attended":
                self._db.execute("UPDATE visitas SET atendida_em=?, espera_s=? WHERE id=?",
                                 (wall_ts, ev.wait_s, vid))
            elif ev.kind in ("yellow", "red"):
                nivel = "amarelo" if ev.kind == "yellow" else "vermelho"
                row = self._db.execute("SELECT alerta_max FROM visitas WHERE id=?", (vid,)).fetchone()
                if _RANK[nivel] > _RANK[row["alerta_max"]]:
                    self._db.execute("UPDATE visitas SET alerta_max=? WHERE id=?", (nivel, vid))
            elif ev.kind == "left":
                self._db.execute("UPDATE visitas SET saiu_em=? WHERE id=?", (wall_ts, vid))
                self._open.pop(ev.table_id, None)
            self._db.commit()

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM visitas ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._db.close()
