"""Desenha polígonos coloridos + cronômetro sobre o frame (ex.: 'T02 0:19', 'T04 Livre')."""
from __future__ import annotations

from typing import Sequence

import cv2
import numpy as np

from .engine import Detection
from .geometry import centroid

# BGR
COLORS = {
    "livre": (80, 190, 60),       # verde
    "ocupada": (40, 90, 235),     # laranja-avermelhado (ocupada, ainda dentro do prazo)
    "amarelo": (0, 215, 255),     # amarelo (passou T1)
    "vermelho": (40, 40, 230),    # vermelho (passou T2)
    "atendida": (200, 150, 60),   # azul (já atendida)
    "revisit": (200, 90, 200),    # roxo (hora de revisitar)
}


def fmt_clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def table_text(t: dict) -> str:
    if t["state"] == "livre":
        return f"{t['label']} Livre"
    return f"{t['label']} {fmt_clock(t['elapsed_s'])}"


def render_frame(frame: np.ndarray, tables: Sequence[dict],
                 detections: Sequence[Detection] = (), badge: str = "") -> np.ndarray:
    h, w = frame.shape[:2]
    out = frame.copy()
    overlay = frame.copy()
    for t in tables:
        pts = np.array([[int(x * w), int(y * h)] for x, y in t["polygon"]], np.int32)
        cv2.fillPoly(overlay, [pts], COLORS.get(t["level"], COLORS["livre"]))
    out = cv2.addWeighted(overlay, 0.30, out, 0.70, 0)

    for t in tables:
        color = COLORS.get(t["level"], COLORS["livre"])
        pts = np.array([[int(x * w), int(y * h)] for x, y in t["polygon"]], np.int32)
        cv2.polylines(out, [pts], True, color, 3, cv2.LINE_AA)
        cx, cy = centroid(t["polygon"])
        text = table_text(t) + (" (sim)" if t.get("simulated") else "")
        scale = max(0.6, w / 1200)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        org = (int(cx * w - tw / 2), int(cy * h + th / 2))
        cv2.rectangle(out, (org[0] - 6, org[1] - th - 6), (org[0] + tw + 6, org[1] + 8), (0, 0, 0), -1)
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)

    for d in detections:
        x1, y1, x2, y2 = map(int, d.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), (255, 255, 255), 1)
        cv2.circle(out, ((x1 + x2) // 2, y2), 5, (255, 0, 255), -1)

    if badge:
        cv2.putText(out, badge, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(out, badge, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return out


def placeholder_frame(width: int = 960, height: int = 540, text: str = "SEM CAMERA") -> np.ndarray:
    img = np.full((height, width, 3), 45, np.uint8)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.2, 2)
    cv2.putText(img, text, ((width - tw) // 2, height // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (200, 200, 200), 2, cv2.LINE_AA)
    return img
