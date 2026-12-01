"""Rotas + WebSocket com TestClient, relógio falso e sem câmera."""
import time

import pytest
from fastapi.testclient import TestClient

from app import config
from app.alerts import AlertManager
from app.detector import NullDetector
from app.engine import Engine
from app.history import History
from app.mesa import Timing
from app.runner import Runner
from app.server import Context, create_app

TABLES = config.tables_from_list([
    {"name": "Mesa 1", "polygon": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.9], [0.1, 0.9]]},
    {"name": "Mesa 2", "polygon": [[0.6, 0.1], [0.9, 0.1], [0.9, 0.9], [0.6, 0.9]]},
])


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    alerts, hist = AlertManager(), History(":memory:")
    engine = Engine(TABLES, Timing(20, 40, 3, 5), listeners=[alerts.handle, hist.handle])
    runner = Runner(engine, None, NullDetector(), clock=clock)
    settings = config.load_settings()
    ctx = Context(engine, runner, alerts, hist, settings, tables_path=tmp_path / "t.json",
                  settings_path=tmp_path / "s.yaml", clock=clock, persist=True, start_runner=False)
    runner.step()  # gera um frame (placeholder) para /api/snapshot.jpg
    return ctx, clock


def test_paginas_e_estaticos(env):
    ctx, _ = env
    with TestClient(create_app(ctx)) as c:
        assert "Painel do Gerente" in c.get("/").text
        g = c.get("/garcom")
        assert g.status_code == 200 and "ATENDI" in g.text
        assert c.get("/static/common.js").status_code == 200
        assert c.get("/manifest.webmanifest").status_code == 200
        assert c.get("/qr.png").headers["content-type"] == "image/png"
        assert c.get("/api/snapshot.jpg").headers["content-type"] == "image/jpeg"
        info = c.get("/api/info").json()
        assert info["garcom_url"].endswith(":8000/garcom")


def test_fluxo_simulacao_alerta_e_atendi(env):
    ctx, clock = env
    with TestClient(create_app(ctx)) as c:
        mesas = c.get("/api/state").json()["tables"]
        assert [m["level"] for m in mesas] == ["livre", "livre"]
        assert c.post("/api/tables/mesa-1/simular", json={"on": True}).json()["simulated"]
        clock.t += 4
        ctx.engine.update(clock.t)
        assert c.get("/api/state").json()["tables"][0]["state"] == "aguardando"

        # "avançar tempo" -> amarelo -> vermelho
        c.post("/api/tables/mesa-1/avancar", json={"seconds": 25})
        c.post("/api/tables/mesa-1/avancar", json={"seconds": 25})
        assert c.get("/api/state").json()["tables"][0]["level"] == "vermelho"

        with c.websocket_connect("/ws") as ws:
            first = ws.receive_json()
            assert first["type"] == "state"
        # alertas gerados ficam disponíveis para o broadcaster
        assert [a["level"] for a in ctx.alerts.recent] == ["amarelo", "vermelho"]

        r = c.post("/api/tables/mesa-1/atendi").json()
        assert r["ok"] and r["tables"][0]["state"] == "atendida"
        assert c.post("/api/tables/mesa-1/atendi").json()["ok"] is False  # já atendida

        hist = c.get("/api/historico").json()["visitas"]
        assert hist[0]["alerta_max"] == "vermelho" and hist[0]["atendida_em"]


def test_websocket_recebe_alerta(env):
    ctx, clock = env
    with TestClient(create_app(ctx)) as c, c.websocket_connect("/ws") as ws:
        ws.receive_json()  # estado inicial
        c.post("/api/tables/mesa-2/simular", json={"on": True})
        clock.t += 4
        ctx.engine.update(clock.t)
        c.post("/api/tables/mesa-2/avancar", json={"seconds": 25})
        msgs = []
        deadline = time.time() + 5
        while time.time() < deadline and not any(m["type"] == "alert" for m in msgs):
            msgs.append(ws.receive_json())
        alert = next(m for m in msgs if m["type"] == "alert")
        assert alert["level"] == "amarelo" and "MESA 2 SEM ATENDIMENTO" in alert["message"]


def test_erros(env):
    ctx, _ = env
    with TestClient(create_app(ctx)) as c:
        assert c.post("/api/tables/xx/atendi").status_code == 404
        assert c.post("/api/tables/mesa-1/avancar", json={"seconds": -5}).status_code == 400
        assert c.post("/api/tables/mesa-1/avancar", json={"seconds": "abc"}).status_code == 400
        assert c.post("/api/preset", json={"name": "inexistente"}).status_code == 400


def test_editar_zonas_persiste_e_preset(env, tmp_path):
    ctx, _ = env
    (tmp_path / "s.yaml").write_text("preset: demo\n", encoding="utf-8")
    with TestClient(create_app(ctx)) as c:
        novas = {"tables": [{"name": "Varanda 7", "polygon": [[0, 0], [1, 0], [1, 1]]}]}
        r = c.put("/api/tables", json=novas).json()
        assert r["tables"][0]["id"] == "varanda-7"
        assert [t.id for t in config.load_tables(tmp_path / "t.json")] == ["varanda-7"]
        assert c.get("/api/state").json()["tables"][0]["label"] == "T07"

        assert c.post("/api/preset", json={"name": "restaurante"}).json()["ok"]
        assert ctx.engine.timing.yellow_after_s == 180
        assert "preset: restaurante" in (tmp_path / "s.yaml").read_text(encoding="utf-8")
