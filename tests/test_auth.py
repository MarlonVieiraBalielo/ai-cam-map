"""Login por PIN: gerente vê tudo; garçom só a tela dele; sem login, nada da câmera."""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.alerts import AlertManager
from app.auth import Auth, garantir_segredos
from app.detector import NullDetector
from app.engine import Engine
from app.history import History
from app.mesa import Timing
from app.runner import Runner
from app.server import Context, create_app

TABLES = config.tables_from_list([
    {"name": "Mesa 1", "polygon": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.9], [0.1, 0.9]]},
])


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def app(tmp_path):
    clock = Clock()
    alerts, hist = AlertManager(), History(":memory:")
    engine = Engine(TABLES, Timing(20, 40, 3, 5), listeners=[alerts.handle, hist.handle])
    runner = Runner(engine, None, NullDetector(), clock=clock)
    runner.step()
    auth = Auth(pin_gerente="111111", pin_garcom="222222", segredo="s" * 32)
    ctx = Context(engine, runner, alerts, hist, config.load_settings(),
                  tables_path=tmp_path / "t.json", settings_path=tmp_path / "s.yaml",
                  clock=clock, persist=False, start_runner=False, auth=auth)
    return create_app(ctx)


def entrar(c: TestClient, pin: str):
    return c.post("/api/entrar", json={"pin": pin})


def test_sem_login_nada_da_camera_nem_da_api(app):
    with TestClient(app) as c:
        assert c.get("/", follow_redirects=False).headers["location"] == "/entrar"
        assert c.get("/garcom", follow_redirects=False).headers["location"] == "/entrar?volta=/garcom"
        assert c.get("/entrar").status_code == 200
        for url in ["/api/state", "/api/info", "/api/snapshot.jpg", "/video", "/api/historico", "/qr.png"]:
            assert c.get(url).status_code == 401, url
        assert c.post("/api/tables/mesa-1/atendi").status_code == 401
        with pytest.raises(Exception):
            with c.websocket_connect("/ws") as ws:
                ws.receive_json()


def test_pin_errado_e_limite_de_tentativas(app):
    with TestClient(app) as c:
        for _ in range(5):
            assert entrar(c, "000000").status_code == 401
        assert entrar(c, "111111").status_code == 429  # bloqueado mesmo com o PIN certo


def test_gerente_ve_tudo(app):
    with TestClient(app) as c:
        r = entrar(c, "111111")
        assert r.status_code == 200 and r.json() == {"papel": "gerente", "ir": "/"}
        assert "httponly" in r.headers["set-cookie"].lower()
        assert c.get("/").status_code == 200
        assert c.get("/api/snapshot.jpg").status_code == 200
        assert c.post("/api/tables/mesa-1/simular", json={"on": True}).status_code == 200
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "state"


def test_garcom_so_atende(app):
    with TestClient(app) as c:
        assert entrar(c, "222222").json() == {"papel": "garcom", "ir": "/garcom"}
        assert c.get("/garcom").status_code == 200
        assert c.get("/api/state").status_code == 200
        assert c.post("/api/tables/mesa-1/atendi").status_code == 200
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "state"
        # nada do gerente: vídeo, imagem, simulação, zonas, preset
        assert c.get("/", follow_redirects=False).status_code == 403
        assert c.get("/api/snapshot.jpg").status_code == 403
        assert c.post("/api/tables/mesa-1/simular", json={"on": True}).status_code == 403
        assert c.put("/api/tables", json={"tables": []}).status_code == 403
        assert c.post("/api/preset", json={"name": "demo"}).status_code == 403


def test_cookie_adulterado_e_sair(app):
    with TestClient(app) as c:
        entrar(c, "222222")
        adulterado = c.cookies.get("sessao").replace("garcom", "gerente")
        c.cookies.clear()
        c.cookies.set("sessao", adulterado)
        assert c.get("/api/snapshot.jpg").status_code == 401
        entrar(c, "111111")
        assert c.post("/api/sair").status_code == 200
        assert c.get("/api/state").status_code == 401


def test_garantir_segredos_gera_e_reaproveita(tmp_path):
    env = tmp_path / ".env"
    env.write_text("TELEGRAM_BOT_TOKEN=\n", encoding="utf-8")
    novos = garantir_segredos(env, {})
    assert set(novos) == {"PIN_GERENTE", "PIN_GARCOM", "SESSAO_SEGREDO"}
    assert len(novos["PIN_GERENTE"]) == 6 and novos["PIN_GERENTE"].isdigit()
    assert novos["PIN_GERENTE"] != novos["PIN_GARCOM"]
    texto = env.read_text(encoding="utf-8")
    assert "TELEGRAM_BOT_TOKEN=" in texto and f"PIN_GERENTE={novos['PIN_GERENTE']}" in texto
    # Já existentes: não gera de novo.
    assert garantir_segredos(env, {"PIN_GERENTE": "1", "PIN_GARCOM": "2", "SESSAO_SEGREDO": "x"}) == {}
