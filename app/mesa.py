"""Estados da mesa: LIVRE → AGUARDANDO → ATENDIDA → LIVRE. O tempo vem de `now`."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Estado(str, Enum):
    LIVRE = "livre"
    AGUARDANDO = "aguardando"
    ATENDIDA = "atendida"


@dataclass(frozen=True)
class Timing:
    """Tempos (segundos) que governam debounce e alertas."""

    yellow_after_s: float = 180.0   # T1: alerta amarelo
    red_after_s: float = 300.0      # T2: alerta vermelho
    occupy_after_s: float = 15.0    # presença contínua para LIVRE -> OCUPADA
    free_after_s: float = 60.0      # ausência contínua para OCUPADA -> LIVRE
    revisit_after_s: float = 0.0    # >0: avisa "revisitar" X s após atendida (0 = desligado)
    reminder_every_s: float = 0.0   # >0: repete alerta vermelho a cada X s (0 = não repete)


@dataclass
class Event:
    """Algo que aconteceu numa mesa. `kind`:
    seated | yellow | red | reminder | attended | revisit | revisited | left
    """

    kind: str
    table_id: str
    table_name: str
    now: float          # tempo (relógio da máquina) em que ocorreu
    wait_s: float = 0.0  # tempo de espera/atendimento relevante ao evento
    attended: bool = False  # em "left": a mesa chegou a ser atendida?


class MesaMachine:
    def __init__(self, table_id: str, name: str, timing: Timing):
        self.table_id = table_id
        self.name = name
        self.timing = timing
        self._reset()

    def _reset(self) -> None:
        self.state = Estado.LIVRE
        self.present_since: float | None = None
        self.absent_since: float | None = None
        self.seated_at: float | None = None
        self.wait_start: float | None = None
        self.served_at: float | None = None
        self.attended_wait: float | None = None
        self.fired: set[str] = set()
        self.last_alert: float | None = None
        self.revisit_due = False

    def _ev(self, kind: str, now: float, wait_s: float = 0.0, attended: bool = False) -> Event:
        return Event(kind, self.table_id, self.name, now, wait_s, attended)

    def update(self, present: bool, now: float) -> list[Event]:
        t = self.timing
        events: list[Event] = []

        if present:
            self.absent_since = None
            if self.present_since is None:
                self.present_since = now
        else:
            self.present_since = None
            if self.absent_since is None:
                self.absent_since = now

        if self.state == Estado.LIVRE:
            if self.present_since is not None and now - self.present_since >= t.occupy_after_s:
                self.state = Estado.AGUARDANDO
                self.seated_at = self.wait_start = self.present_since
                self.fired = set()
                self.last_alert = None
                # wait_s = há quanto tempo a pessoa já estava lá quando confirmamos
                events.append(self._ev("seated", now, wait_s=now - self.seated_at))
        else:
            if self.absent_since is not None and now - self.absent_since >= t.free_after_s:
                events.append(self._ev("left", now, attended=self.state == Estado.ATENDIDA))
                self._reset()
                return events

        if self.state == Estado.AGUARDANDO:
            events += self._check_alerts(now)
        elif self.state == Estado.ATENDIDA:
            if (t.revisit_after_s > 0 and not self.revisit_due
                    and now - self.served_at >= t.revisit_after_s):
                self.revisit_due = True
                events.append(self._ev("revisit", now, wait_s=now - self.served_at))
        return events

    def _check_alerts(self, now: float) -> list[Event]:
        t = self.timing
        elapsed = now - self.wait_start
        out: list[Event] = []
        if elapsed >= t.yellow_after_s and "yellow" not in self.fired:
            self.fired.add("yellow")
            self.last_alert = now
            out.append(self._ev("yellow", now, elapsed))
        if elapsed >= t.red_after_s and "red" not in self.fired:
            self.fired.add("red")
            self.last_alert = now
            out.append(self._ev("red", now, elapsed))
        elif ("red" in self.fired and t.reminder_every_s > 0
              and now - self.last_alert >= t.reminder_every_s):
            self.last_alert = now
            out.append(self._ev("reminder", now, elapsed))
        return out

    def attend(self, now: float) -> list[Event]:
        if self.state == Estado.AGUARDANDO:
            self.state = Estado.ATENDIDA
            self.served_at = now
            self.attended_wait = now - self.wait_start
            self.revisit_due = False
            return [self._ev("attended", now, self.attended_wait)]
        if self.state == Estado.ATENDIDA and self.revisit_due:
            self.served_at = now
            self.revisit_due = False
            return [self._ev("revisited", now, 0.0)]
        return []

    def reset(self) -> None:
        """Volta a mesa para LIVRE sem gerar eventos (uso: simulação/administração)."""
        self._reset()

    def shift(self, seconds: float) -> None:
        """'Avança o tempo': empurra todos os marcadores para o passado."""
        for attr in ("present_since", "absent_since", "seated_at", "wait_start",
                     "served_at", "last_alert"):
            v = getattr(self, attr)
            if v is not None:
                setattr(self, attr, v - seconds)

    def elapsed(self, now: float) -> float:
        """Cronômetro exibido: espera (AGUARDANDO) ou tempo desde o atendimento."""
        if self.state == Estado.AGUARDANDO:
            return max(0.0, now - self.wait_start)
        if self.state == Estado.ATENDIDA:
            return max(0.0, now - self.served_at)
        return 0.0

    def level(self, now: float) -> str:
        """livre | ocupada | amarelo | vermelho | atendida | revisit (para cores)."""
        if self.state == Estado.LIVRE:
            return "livre"
        if self.state == Estado.ATENDIDA:
            return "revisit" if self.revisit_due else "atendida"
        e = now - self.wait_start
        if e >= self.timing.red_after_s:
            return "vermelho"
        if e >= self.timing.yellow_after_s:
            return "amarelo"
        return "ocupada"
