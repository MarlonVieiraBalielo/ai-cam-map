"""Sincroniza eventos e atendimentos com o app da equipe. O PC da câmera inicia o POST para `/integracao/camera/sincronizar`."""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

import httpx

from .engine import Engine
from .geometry import Table
from .mesa import Event

# Evento do engine -> evento da API. Os demais (seated, revisit...) não vão.
TIPOS = {"yellow": "alerta", "red": "alerta", "reminder": "alerta",
         "attended": "atendida", "left": "livre"}
MAX_FILA = 200  # sem rede por muito tempo: guarda só os mais recentes


def numero_da_mesa(t: Table) -> Optional[int]:
    """Número da mesa no cardápio: o campo `mesa` ou o número do nome."""
    if t.mesa is not None:
        return t.mesa
    m = re.search(r"(\d+)", t.name)
    return int(m.group(1)) if m else None


class Sincronizador:
    def __init__(self, url: str, chave: str, engine: Engine,
                 clock: Callable[[], float] = time.monotonic,
                 intervalo_s: float = 3.0,
                 transporte: Optional[httpx.BaseTransport] = None):
        self.url = url.rstrip("/")
        self.chave = chave
        self.engine = engine
        self.clock = clock
        self.intervalo_s = intervalo_s
        self.ligada = bool(self.url and self.chave)
        self._fila: list[dict] = []
        self._lock = threading.Lock()
        self._aplicando: set[str] = set()  # mesas recebendo "Atendido" do app
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._estado = {"ok": False, "erro": None, "ultimaEm": None}
        self._cliente = (httpx.Client(timeout=10, transport=transporte) if self.ligada else None)

    def handle(self, ev: Event, wall_ts: float) -> None:
        """Listener do Engine: enfileira o que interessa ao app da equipe."""
        if not self.ligada:
            return
        tipo = TIPOS.get(ev.kind)
        if tipo is None:
            return
        if tipo == "atendida" and ev.table_id in self._aplicando:
            return  # veio do app: não manda de volta
        mesa = self._mesa_de(ev.table_id)
        if mesa is None:
            return
        item = {"mesa": mesa, "tipo": tipo}
        if tipo == "alerta":
            item["esperaSeg"] = round(ev.wait_s)
        with self._lock:
            self._fila.append(item)
            del self._fila[:-MAX_FILA]

    def _mesa_de(self, table_id: str) -> Optional[int]:
        t = next((t for t in self.engine.tables if t.id == table_id), None)
        return numero_da_mesa(t) if t else None

    def sincronizar_uma_vez(self) -> None:
        if not self.ligada or self._cliente is None:
            return
        with self._lock:
            lote = list(self._fila)
        try:
            r = self._cliente.post(
                f"{self.url}/integracao/camera/sincronizar",
                json={"eventos": lote},
                headers={"Authorization": f"Bearer {self.chave}"},
            )
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            atendidas = r.json().get("atendidas", [])
        except Exception as exc:
            self._estado.update(ok=False, erro=str(exc) or exc.__class__.__name__)
            return
        with self._lock:
            del self._fila[:len(lote)]  # Preserva eventos recebidos durante o envio.
        self._estado.update(ok=True, erro=None, ultimaEm=time.time())
        self._aplicar_atendidas(atendidas)

    def _aplicar_atendidas(self, numeros: list[int]) -> None:
        for t in self.engine.tables:
            if numero_da_mesa(t) in numeros:
                self._aplicando.add(t.id)
                try:
                    self.engine.attend(t.id, self.clock())
                finally:
                    self._aplicando.discard(t.id)

    def estado(self) -> dict:
        return {"ligada": self.ligada, **self._estado}

    def start(self) -> None:
        if not self.ligada or self._thread:
            return
        self._thread = threading.Thread(target=self._laco, name="integracao", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._parar.set()
        if self._cliente:
            self._cliente.close()

    def _laco(self) -> None:
        while not self._parar.wait(self.intervalo_s):
            self.sincronizar_uma_vez()
