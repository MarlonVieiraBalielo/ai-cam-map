"""Ponta a ponta SEM webcam: vídeo sintético -> detector -> engine -> alerta.
O tempo vem do número do frame (sem sleep). Há também um teste real do YOLO."""
from pathlib import Path

import cv2
import pytest

from app import config
from app.alerts import AlertManager
from app.detector import BlobDetector
from app.engine import Engine
from app.history import History
from app.mesa import Timing
from tools.synthetic import FPS, make_video

ROOT = Path(__file__).resolve().parent.parent


def test_video_sintetico_gera_alertas(tmp_path):
    video = make_video(tmp_path / "v.mp4", 60)
    tables = config.load_tables(ROOT / "config" / "tables_demo.json")
    alerts, hist = AlertManager(), History(":memory:")
    eng = Engine(tables, Timing(20, 40, 3, 5), listeners=[alerts.handle, hist.handle])
    det = BlobDetector()

    cap = cv2.VideoCapture(str(video))
    i, log = 0, []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        now = i / FPS
        for ev in eng.update(now, det.detect(frame), (w, h)):
            log.append((ev.kind, ev.table_id, round(now)))
        i += 1
    cap.release()

    assert i == 600
    # Mesa 1: pessoa chega ~2 s (pés entram na zona ~5 s) e fica -> amarelo e vermelho.
    k1 = [(k, t) for k, tid, t in log if tid == "mesa-1"]
    assert [k for k, _ in k1][:3] == ["seated", "yellow", "red"]
    # Mesa 2: pessoa sai aos 40 s; depois some (free_after 5 s)
    k2 = [k for k, tid, _ in log if tid == "mesa-2"]
    assert k2[0] == "seated" and k2[-1] == "left"
    # Mesa 3 nunca ocupada
    assert not [1 for _, tid, _ in log if tid == "mesa-3"]
    # Alertas gerados e histórico gravado
    assert [a["table_id"] for a in alerts.recent if a["level"] == "vermelho"] == ["mesa-1"]
    assert {v["mesa_id"] for v in hist.recent()} == {"mesa-1", "mesa-2"}


def test_yolo_detecta_pessoas_em_imagem_real():
    """Usa a bus.jpg que acompanha o Ultralytics (4 pessoas). Baixa o yolov8n.pt na 1ª vez."""
    pytest.importorskip("ultralytics")
    from ultralytics.utils import ASSETS
    from app.detector import YoloDetector

    img = cv2.imread(str(ASSETS / "bus.jpg"))
    dets = YoloDetector("yolov8n.pt", 0.35, 640).detect(img)
    assert len(dets) >= 3
    h, w = img.shape[:2]
    assert all(0 <= d.box[0] < d.box[2] <= w and 0 <= d.box[1] < d.box[3] <= h for d in dets)
