import pytest

from app.alerts import AlertManager, TelegramSender, build_message, human_duration
from app.config import tables_from_list
from app.engine import Detection, Engine
from app.geometry import Table
from app.history import History
from app.mesa import Timing

DEMO = Timing(20, 40, 3, 5)
FRAME = (1000, 500)
T1 = Table("t1", "Mesa 1", [(0.1, 0.1), (0.4, 0.1), (0.4, 0.9), (0.1, 0.9)])
T2 = Table("t2", "Mesa 2", [(0.6, 0.1), (0.9, 0.1), (0.9, 0.9), (0.6, 0.9)])


def pessoa(x_centro, y_pe):
    """Caixa 40x100 px cujo 'pé' está em (x_centro, y_pe)."""
    return Detection((x_centro - 20, y_pe - 100, x_centro + 20, y_pe))


def novo():
    log = []
    eng = Engine([T1, T2], DEMO, listeners=[lambda ev, ts: log.append(ev.kind + ":" + ev.table_id)],
                 wall=lambda: 1000.0)
    return eng, log


def test_presenca_usa_base_da_caixa():
    eng, _ = novo()
    # Cabeça fora da zona (y=0.05*500=25 < 50), mas os pés (y=300) dentro.
    d = Detection((230, 25, 270, 300))
    assert eng.presence_from_detections([d], FRAME) == {"t1": True, "t2": False}
    # Pé fora (y_pé = 480/500=0.96 > 0.9), corpo dentro -> não conta.
    d2 = Detection((230, 100, 270, 480))
    assert eng.presence_from_detections([d2], FRAME) == {"t1": False, "t2": False}


def test_fluxo_deteccao_ate_vermelho():
    eng, log = novo()
    for t in range(0, 45):
        eng.update(t, [pessoa(250, 300)], FRAME)
    assert log == ["seated:t1", "yellow:t1", "red:t1"]
    snap = {s["id"]: s for s in eng.snapshot(44)}
    assert snap["t1"]["level"] == "vermelho" and snap["t2"]["level"] == "livre"


def test_duas_mesas_independentes():
    eng, log = novo()
    for t in range(0, 30):
        dets = [pessoa(250, 300)] + ([pessoa(750, 300)] if t >= 10 else [])
        eng.update(t, dets, FRAME)
    assert "seated:t1" in log and "seated:t2" in log
    assert "yellow:t1" in log and "yellow:t2" not in log


def test_none_mantem_ultima_presenca():
    eng, log = novo()
    for t in range(0, 5):
        eng.update(t, [pessoa(250, 300)], FRAME)
    for t in range(5, 30):
        eng.update(t)  # tick sem frame
    assert "yellow:t1" in log


def test_atender_e_ids_invalidos():
    eng, log = novo()
    for t in range(0, 10):
        eng.update(t, [pessoa(250, 300)], FRAME)
    assert eng.can_attend("t1") and not eng.can_attend("t2")
    assert eng.attend("t1", 10) is True
    assert not eng.can_attend("t1")
    assert eng.attend("t1", 11) is False
    with pytest.raises(KeyError):
        eng.attend("nope", 1)


def test_simulacao_ocupacao_e_avanco_de_tempo():
    eng, log = novo()
    eng.sim_set("t2", True, now=0)
    eng.update(5)
    assert eng.snapshot(5)[1]["simulated"] and "seated:t2" in log
    eng.sim_advance("t2", 30, now=5)   # +30 s -> amarelo
    assert "yellow:t2" in log and "red:t2" not in log
    eng.sim_advance("t2", 30, now=5)   # +30 s -> vermelho
    assert "red:t2" in log
    assert eng.sim_set("t2", None, now=6) is False  # alterna para desligado
    eng.update(20)  # 5 s sem ninguém -> livre
    assert log[-1] == "left:t2"


def test_reset_table():
    eng, _ = novo()
    eng.sim_set("t1", True, 0)
    eng.update(10)
    eng.reset_table("t1")
    assert eng.snapshot(10)[0]["state"] == "livre"


def test_listener_com_erro_nao_derruba():
    eng = Engine([T1], DEMO, listeners=[lambda e, t: 1 / 0])
    eng.sim_set("t1", True, 0)
    eng.update(10)  # não levanta


def test_set_tables_e_validacao():
    tabs = tables_from_list([
        {"name": "Mesa 1", "polygon": [[0, 0], [1, 0], [1, 1]]},
        {"name": "Ruim", "polygon": [[0, 0], [1, 1]]},   # < 3 pontos: ignorada
        {"name": "Mesa 1", "polygon": [[2, -1], [0.5, 0.5], [0, 0]]},  # nome repetido, fora de [0,1]
    ])
    assert [t.id for t in tabs] == ["mesa-1", "mesa-1-2"]
    assert max(c for t in tabs for p in t.polygon for c in p) <= 1.0


# ------------------------------------------------------------------ alertas
def test_mensagens():
    assert human_duration(45) == "45 s"
    assert human_duration(130) == "2 min 10 s"
    assert human_duration(300) == "5 min"
    from app.mesa import Event
    assert build_message(Event("red", "t", "Mesa 3", 0, 125)) == "MESA 3 SEM ATENDIMENTO HÁ 2 MIN 5 S"


def test_alert_manager_gera_so_alertas_e_drena():
    am = AlertManager()
    eng = Engine([T1], DEMO, listeners=[am.handle])
    eng.sim_set("t1", True, 0)
    for t in range(0, 60):
        eng.update(t)
    levels = [a["level"] for a in am.drain()]
    assert levels == ["amarelo", "vermelho"]  # "seated" não é alerta
    assert am.drain() == []  # já consumidos
    assert len(am.recent) == 2


def test_telegram_so_quando_configurado_e_sem_vazar_token():
    enviados = []

    class Fake(TelegramSender):
        def send(self, text):
            enviados.append(text)

    am = AlertManager(telegram=Fake("TOKEN", "CHAT"))
    eng = Engine([T1], DEMO, listeners=[am.handle])
    eng.sim_set("t1", True, 0)
    for t in range(0, 45):
        eng.update(t)
    assert len(enviados) == 2 and "TOKEN" not in enviados[0]


def test_telegram_sender_posta_na_api_sem_rede():
    chamadas = []
    import time
    s = TelegramSender("tok", "42", post=lambda url, **kw: chamadas.append((url, kw)))
    s.send("oi")
    for _ in range(50):
        if chamadas:
            break
        time.sleep(0.02)
    assert chamadas and chamadas[0][1]["json"] == {"chat_id": "42", "text": "oi"}


# ------------------------------------------------------------------ histórico
def test_historico_registra_visita():
    h = History(":memory:")
    eng = Engine([T1], DEMO, listeners=[h.handle], wall=lambda: 5000.0)
    eng.sim_set("t1", True, 0)
    for t in range(0, 30):
        eng.update(t)
    eng.attend("t1", 30)
    eng.sim_set("t1", False, 30)
    for t in range(31, 40):
        eng.update(t)
    rows = h.recent()
    assert len(rows) == 1
    r = rows[0]
    assert r["mesa_id"] == "t1" and r["espera_s"] == 30 and r["alerta_max"] == "amarelo"
    assert r["atendida_em"] and r["saiu_em"]
