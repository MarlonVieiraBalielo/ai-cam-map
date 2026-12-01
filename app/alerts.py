"""Alertas no painel e no Telegram."""
from __future__ import annotations

import itertools
import threading
from collections import deque
from typing import Callable, Optional

import requests

from .mesa import Event

ALERT_KINDS = {"yellow": "amarelo", "red": "vermelho", "reminder": "vermelho", "revisit": "revisit"}


def human_duration(seconds: float) -> str:
    """45 -> '45 s'; 130 -> '2 min 10 s'; 300 -> '5 min'."""
    s = int(round(seconds))
    if s < 60:
        return f"{s} s"
    m, r = divmod(s, 60)
    return f"{m} min" if r == 0 else f"{m} min {r} s"


def build_message(ev: Event) -> str:
    nome = ev.table_name.upper()
    if ev.kind == "revisit":
        return f"{nome}: hora de voltar à mesa"
    return f"{nome} SEM ATENDIMENTO HÁ {human_duration(ev.wait_s).upper()}"


class TelegramSender:

    def __init__(self, token: str, chat_id: str, post: Callable = requests.post):
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._chat = chat_id
        self._post = post

    def send(self, text: str) -> None:
        def _go():
            try:
                self._post(self._url, json={"chat_id": self._chat, "text": text}, timeout=10)
            except Exception as exc:
                print(f"[telegram] falha no envio: {exc!r}")
        threading.Thread(target=_go, daemon=True).start()


class AlertManager:
    """Guarda os alertas recentes (para o WebSocket) e dispara canais extras."""

    def __init__(self, telegram: Optional[TelegramSender] = None, keep: int = 50):
        self.telegram = telegram
        self.recent: deque[dict] = deque(maxlen=keep)
        self._pending: deque[dict] = deque()
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def handle(self, ev: Event, wall_ts: float) -> Optional[dict]:
        """Listener do Engine. Eventos que não são alerta retornam None."""
        level = ALERT_KINDS.get(ev.kind)
        if level is None:
            return None
        alert = {
            "id": next(self._ids),
            "level": level,
            "kind": ev.kind,
            "table_id": ev.table_id,
            "table_name": ev.table_name,
            "wait_s": round(ev.wait_s, 1),
            "message": build_message(ev),
            "ts": wall_ts,
        }
        with self._lock:
            self.recent.append(alert)
            self._pending.append(alert)
        if self.telegram:
            icon = "🔴" if level == "vermelho" else "🟡" if level == "amarelo" else "🔔"
            self.telegram.send(f"{icon} {alert['message']}")
        return alert

    def drain(self) -> list[dict]:
        """Alertas novos desde a última chamada (consumido pelo broadcaster do WebSocket)."""
        with self._lock:
            items = list(self._pending)
            self._pending.clear()
            return items
