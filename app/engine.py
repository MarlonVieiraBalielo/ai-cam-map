"""Aplica as detecções às zonas. O relógio é injetado para permitir testes com tempo simulado."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from .geometry import Table, foot_point, point_in_polygon
from .mesa import Estado, Event, MesaMachine, Timing


@dataclass
class Detection:
    """Uma pessoa detectada: caixa em pixels (x1,y1,x2,y2)."""

    box: tuple[float, float, float, float]
    conf: float = 1.0
    track_id: int = -1


Listener = Callable[[Event, float], None]  # (evento, timestamp de parede)


class Engine:
    def __init__(self, tables: Sequence[Table], timing: Timing,
                 listeners: Sequence[Listener] = (), wall: Callable[[], float] = time.time):
        self._lock = threading.RLock()
        self.timing = timing
        self.listeners: list[Listener] = list(listeners)
        self.wall = wall
        self.tables: list[Table] = []
        self.machines: dict[str, MesaMachine] = {}
        self.detected: dict[str, bool] = {}
        self.sim: dict[str, bool] = {}
        self.last_now = 0.0
        self.set_tables(tables)

    def set_tables(self, tables: Sequence[Table]) -> None:
        with self._lock:
            self.tables = list(tables)
            self.machines = {t.id: MesaMachine(t.id, t.name, self.timing) for t in self.tables}
            self.detected = {t.id: False for t in self.tables}
            self.sim = {}

    def set_timing(self, timing: Timing) -> None:
        with self._lock:
            self.timing = timing
            for m in self.machines.values():
                m.timing = timing

    def presence_from_detections(self, detections: Sequence[Detection],
                                 frame_size: tuple[int, int]) -> dict[str, bool]:
        """Para cada mesa: há alguém com o 'pé' (base da caixa) dentro do polígono?"""
        w, h = frame_size
        feet = []
        for d in detections:
            fx, fy = foot_point(d.box)
            feet.append((fx / w, fy / h))
        return {t.id: any(point_in_polygon(f, t.polygon) for f in feet) for t in self.tables}

    def update(self, now: float, detections: Optional[Sequence[Detection]] = None,
               frame_size: Optional[tuple[int, int]] = None) -> list[Event]:
        """Avança o tempo. `detections=None` mantém a última presença conhecida."""
        with self._lock:
            self.last_now = now
            if detections is not None and frame_size:
                self.detected = self.presence_from_detections(detections, frame_size)
            events: list[Event] = []
            for t in self.tables:
                present = self.detected.get(t.id, False) or self.sim.get(t.id, False)
                events += self.machines[t.id].update(present, now)
            self._emit(events)
            return events

    def _emit(self, events: Sequence[Event]) -> None:
        for ev in events:
            ts = self.wall()
            for fn in self.listeners:
                try:
                    fn(ev, ts)
                except Exception as exc:  # um listener quebrado não derruba o sistema
                    print(f"[engine] falha ao publicar evento: {exc!r}")

    def attend(self, table_id: str, now: float) -> bool:
        with self._lock:
            m = self.machines.get(table_id)
            if not m:
                raise KeyError(table_id)
            events = m.attend(now)
            self._emit(events)
            return bool(events)

    def sim_set(self, table_id: str, on: Optional[bool], now: float) -> bool:
        """Liga/desliga a ocupação simulada. `on=None` alterna. Retorna o novo valor."""
        with self._lock:
            if table_id not in self.machines:
                raise KeyError(table_id)
            value = (not self.sim.get(table_id, False)) if on is None else bool(on)
            if value:
                self.sim[table_id] = True
            else:
                self.sim.pop(table_id, None)
            self.update(now)
            return value

    def sim_advance(self, table_id: str, seconds: float, now: float) -> None:
        with self._lock:
            m = self.machines.get(table_id)
            if not m:
                raise KeyError(table_id)
            m.shift(float(seconds))
            self.update(now)

    def reset_table(self, table_id: str) -> None:
        with self._lock:
            m = self.machines.get(table_id)
            if not m:
                raise KeyError(table_id)
            m.reset()
            self.sim.pop(table_id, None)
            self.detected[table_id] = False

    def snapshot(self, now: Optional[float] = None) -> list[dict]:
        with self._lock:
            now = self.last_now if now is None else now
            out = []
            for t in self.tables:
                m = self.machines[t.id]
                out.append({
                    "id": t.id,
                    "name": t.name,
                    "label": t.label,
                    "state": m.state.value,
                    "level": m.level(now),
                    "elapsed_s": round(m.elapsed(now), 1),
                    "simulated": bool(self.sim.get(t.id)),
                    "detected": bool(self.detected.get(t.id)),
                    "revisit_due": m.revisit_due,
                    "attended_wait_s": None if m.attended_wait is None else round(m.attended_wait, 1),
                    "polygon": [[round(x, 4), round(y, 4)] for x, y in t.polygon],
                })
            return out

    def can_attend(self, table_id: str) -> bool:
        m = self.machines.get(table_id)
        return bool(m and (m.state == Estado.AGUARDANDO or (m.state == Estado.ATENDIDA and m.revisit_due)))
