"""Sincronizador câmera -> API do restaurante (servidor falso via httpx.MockTransport)."""
import json

import httpx

from app import config
from app.engine import Engine
from app.integracao import Sincronizador, numero_da_mesa
from app.mesa import Timing

TABLES = config.tables_from_list([
    {"name": "Mesa 3", "polygon": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.9], [0.1, 0.9]]},
    {"name": "Varanda", "mesa": 12, "polygon": [[0.6, 0.1], [0.9, 0.1], [0.9, 0.9], [0.6, 0.9]]},
    {"name": "Balcão", "polygon": [[0.0, 0.0], [0.1, 0.0], [0.1, 0.1]]},
])


class Servidor:
    """Guarda o que recebeu e responde o que o teste mandar."""

    def __init__(self):
        self.recebidos: list[dict] = []
        self.headers: list[dict] = []
        self.atendidas: list[int] = []
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.headers.append(dict(request.headers))
        self.recebidos.append(json.loads(request.content))
        if self.status != 200:
            return httpx.Response(self.status, json={"mensagem": "erro"})
        resposta, self.atendidas = {"atendidas": self.atendidas}, []
        return httpx.Response(200, json=resposta)


def montar():
    servidor = Servidor()
    engine = Engine(TABLES, Timing(20, 40, 3, 5))
    sinc = Sincronizador("https://cardapio.exemplo/api/", "cam_chave", engine,
                         clock=lambda: engine.last_now,
                         transporte=httpx.MockTransport(servidor))
    engine.listeners.append(sinc.handle)
    return servidor, engine, sinc


def ocupar(engine, table_id, ate):
    engine.sim_set(table_id, True, 0)
    for t in range(0, ate + 1):
        engine.update(float(t))


def test_numero_da_mesa():
    assert [numero_da_mesa(t) for t in TABLES] == [3, 12, None]


def test_alerta_vai_com_chave_e_espera():
    servidor, engine, sinc = montar()
    ocupar(engine, "mesa-3", 30)  # passa do amarelo (20 s)
    sinc.sincronizar_uma_vez()
    assert servidor.headers[-1]["authorization"] == "Bearer cam_chave"
    eventos = servidor.recebidos[-1]["eventos"]
    assert eventos[0]["mesa"] == 3 and eventos[0]["tipo"] == "alerta"
    assert eventos[0]["esperaSeg"] >= 20
    assert sinc.estado()["ok"] is True
    # Enviado não é reenviado.
    sinc.sincronizar_uma_vez()
    assert servidor.recebidos[-1]["eventos"] == []


def test_mesa_sem_numero_nao_vai():
    servidor, engine, sinc = montar()
    ocupar(engine, "balcao", 30)
    sinc.sincronizar_uma_vez()
    assert servidor.recebidos[-1]["eventos"] == []


def test_atendida_no_app_volta_e_nao_ecoa():
    servidor, engine, sinc = montar()
    ocupar(engine, "varanda", 30)
    sinc.sincronizar_uma_vez()
    servidor.atendidas = [12]
    sinc.sincronizar_uma_vez()
    assert engine.machines["varanda"].state.value == "atendida"
    sinc.sincronizar_uma_vez()
    assert servidor.recebidos[-1]["eventos"] == []  # sem eco do "attended"


def test_atendi_na_camera_e_mesa_livre_viram_eventos():
    servidor, engine, sinc = montar()
    ocupar(engine, "mesa-3", 30)
    engine.attend("mesa-3", 30.0)
    engine.sim_set("mesa-3", False, 30.0)
    for t in range(31, 40):
        engine.update(float(t))
    sinc.sincronizar_uma_vez()
    tipos = [e["tipo"] for e in servidor.recebidos[-1]["eventos"]]
    assert tipos == ["alerta", "atendida", "livre"]


def test_falha_guarda_eventos_para_depois():
    servidor, engine, sinc = montar()
    ocupar(engine, "mesa-3", 30)
    servidor.status = 401
    sinc.sincronizar_uma_vez()
    assert sinc.estado()["ok"] is False and "401" in sinc.estado()["erro"]
    servidor.status = 200
    sinc.sincronizar_uma_vez()
    assert [e["tipo"] for e in servidor.recebidos[-1]["eventos"]] == ["alerta"]


def test_desligado_sem_url_ou_chave():
    engine = Engine(TABLES, Timing(20, 40, 3, 5))
    sinc = Sincronizador("", "", engine, clock=lambda: 0.0)
    assert sinc.estado() == {"ligada": False, "ok": False, "erro": None, "ultimaEm": None}
