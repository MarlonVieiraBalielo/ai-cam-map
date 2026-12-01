"""Gera um vídeo SINTÉTICO de teste (sem câmera, sem pessoas reais).

Cena 640x360 com 3 mesas (retângulos) e "pessoas" magenta que entram, sentam e saem.
Combine com --detector synthetic. Roteiro (segundos):
  Mesa 1: pessoa chega em 2 s e fica até o fim.
  Mesa 2: pessoa chega em 8 s e sai em 40 s.
  Mesa 3: vazia.
Uso: python tools/synthetic.py [saida.mp4] [duracao_s]
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

W, H, FPS = 640, 360, 10
# centro (x, y_pé) de cada mesa, em pixels — coincide com config/tables_demo.json
SEATS = {1: (0.175 * W, 0.80 * H), 2: (0.505 * W, 0.80 * H)}
DOOR = (0.5 * W, 0.10 * H)
MAGENTA = (255, 0, 255)  # BGR


def person_at(frame, foot_x, foot_y, w=36, h=90):
    x1, y1 = int(foot_x - w / 2), int(foot_y - h)
    cv2.rectangle(frame, (x1, y1), (x1 + w, int(foot_y)), MAGENTA, -1)
    cv2.circle(frame, (int(foot_x), y1 - 10), 12, MAGENTA, -1)


def lerp(a, b, t):
    t = min(1.0, max(0.0, t))
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def scene(t: float) -> np.ndarray:
    frame = np.full((H, W, 3), 70, np.uint8)
    cv2.rectangle(frame, (0, int(0.2 * H)), (W, H), (95, 95, 100), -1)
    for i, cx in enumerate((0.175, 0.505, 0.825), 1):  # mesas desenhadas
        x1, x2 = int((cx - 0.10) * W), int((cx + 0.10) * W)
        cv2.rectangle(frame, (x1, int(0.55 * H)), (x2, int(0.80 * H)), (60, 90, 130), -1)
    # pessoa 1: chega em t=2 (caminha 3 s), fica
    if t >= 2:
        person_at(frame, *lerp(DOOR, SEATS[1], (t - 2) / 3))
    # pessoa 2: chega em t=8, sai em t=40
    if 8 <= t < 43:
        p = lerp(DOOR, SEATS[2], (t - 8) / 3) if t < 40 else lerp(SEATS[2], DOOR, (t - 40) / 3)
        person_at(frame, *p)
    return frame


def make_video(path: str | Path, duration_s: float = 60) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    if not vw.isOpened():
        raise RuntimeError("não consegui criar o vídeo (codec mp4v indisponível)")
    for i in range(int(duration_s * FPS)):
        vw.write(scene(i / FPS))
    vw.release()
    return path


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/test_video.mp4"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 60
    print("Vídeo de teste gerado em:", make_video(out, dur))
