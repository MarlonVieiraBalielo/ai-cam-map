"""Thread principal de processamento: câmera -> detector -> engine -> frame anotado."""
from __future__ import annotations

import threading
import time
from typing import Optional

import cv2

from .camera import CameraSource
from .detector import Detector
from .engine import Engine
from .render import placeholder_frame, render_frame


class Runner(threading.Thread):
    def __init__(self, engine: Engine, camera: Optional[CameraSource], detector: Detector,
                 process_fps: float = 6.0, clock=time.monotonic, jpeg_quality: int = 80):
        super().__init__(daemon=True, name="runner")
        self.engine = engine
        self.camera = camera
        self.detector = detector
        self.period = 1.0 / max(0.5, process_fps)
        self.clock = clock
        self.quality = jpeg_quality
        self._stop_evt = threading.Event()
        self._cond = threading.Condition()
        self.frame_id = 0
        self.jpeg: bytes = b""       # frame anotado (painel)
        self.raw_jpeg: bytes = b""   # frame cru (edição de zonas)
        self.fps = 0.0
        self.detector_error = ""

    @property
    def camera_status(self) -> dict:
        cam = self.camera
        return {
            "connected": bool(cam and cam.active_source is not None and not cam.error),
            "source": None if not cam else cam.active_source,
            "error": "" if not cam else cam.error,
            "fps": round(self.fps, 1),
            "detector_error": self.detector_error,
        }

    def step(self) -> None:
        frame = self.camera.read() if self.camera else None
        has_cam = frame is not None
        if not has_cam:
            frame = placeholder_frame()
        h, w = frame.shape[:2]

        dets = []
        if has_cam:
            try:
                dets = list(self.detector.detect(frame))
                self.detector_error = ""
            except Exception as exc:  # detector falhou: segue só com simulação
                self.detector_error = repr(exc)[:200]
        self.engine.update(self.clock(), dets, (w, h))

        annotated = render_frame(frame, self.engine.snapshot(), dets)
        ok1, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        ok2, raw = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        with self._cond:
            if ok1:
                self.jpeg = buf.tobytes()
            if ok2:
                self.raw_jpeg = raw.tobytes()
            self.frame_id += 1
            self._cond.notify_all()

    def run(self) -> None:
        last = self.clock()
        while not self._stop_evt.is_set():
            t0 = self.clock()
            self.step()
            used = self.clock() - t0
            self.fps = 1.0 / max(1e-3, self.clock() - last)
            last = self.clock()
            self._stop_evt.wait(max(0.0, self.period - used))

    def wait_frame(self, after_id: int, timeout: float = 2.0) -> int:
        with self._cond:
            self._cond.wait_for(lambda: self.frame_id > after_id or self._stop_evt.is_set(), timeout)
            return self.frame_id

    def stop(self) -> None:
        self._stop_evt.set()
        with self._cond:
            self._cond.notify_all()
        if self.camera:
            self.camera.close()
