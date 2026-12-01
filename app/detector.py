"""Detecção de pessoas com YOLO ou por cor no vídeo sintético."""
from __future__ import annotations

from typing import Protocol, Sequence

import cv2
import numpy as np

from .engine import Detection


class Detector(Protocol):
    def detect(self, frame: np.ndarray) -> Sequence[Detection]: ...


class NullDetector:
    def detect(self, frame: np.ndarray) -> list[Detection]:
        return []


class YoloDetector:
    """YOLO (classe 'person') com rastreamento ByteTrack embutido no Ultralytics."""

    def __init__(self, model: str = "yolov8n.pt", conf: float = 0.35, imgsz: int = 640):
        from ultralytics import YOLO  # import tardio: demora e é pesado
        self.model = YOLO(model)
        self.conf = conf
        self.imgsz = imgsz

    def detect(self, frame: np.ndarray) -> list[Detection]:
        res = self.model.track(
            frame, persist=True, classes=[0], conf=self.conf, imgsz=self.imgsz,
            tracker="bytetrack.yaml", verbose=False,
        )[0]
        boxes = res.boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [-1] * len(xyxy)
        return [Detection(tuple(map(float, b)), float(c), int(i)) for b, c, i in zip(xyxy, confs, ids)]


class BlobDetector:
    """Detecta figuras magenta (HSV) como pessoas. Apenas para o vídeo sintético."""

    def __init__(self, min_area: int = 300):
        self.min_area = min_area

    def detect(self, frame: np.ndarray) -> list[Detection]:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (140, 120, 120), (170, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for i, c in enumerate(contours):
            if cv2.contourArea(c) < self.min_area:
                continue
            x, y, w, h = cv2.boundingRect(c)
            out.append(Detection((float(x), float(y), float(x + w), float(y + h)), 1.0, i))
        return out


def build_detector(settings: dict, kind: str | None = None) -> Detector:
    cfg = settings["detector"]
    kind = kind or cfg["kind"]
    if kind == "yolo":
        return YoloDetector(cfg["model"], cfg["conf"], cfg["imgsz"])
    if kind == "synthetic":
        return BlobDetector()
    if kind == "none":
        return NullDetector()
    raise ValueError(f"detector inválido: {kind}")
