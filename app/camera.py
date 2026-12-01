"""Captura de vídeo. A thread mantém só o frame mais recente para evitar atraso."""
from __future__ import annotations

import sys
import threading
import time
from typing import Optional

import cv2
import numpy as np


def parse_source(value) -> int | str:
    """'0' -> 0 (webcam); 'video.mp4' / 'rtsp://...' continuam texto."""
    if isinstance(value, int):
        return value
    s = str(value).strip()
    return int(s) if s.isdigit() else s


def _open_index(index: int) -> Optional[cv2.VideoCapture]:
    backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
    for backend in backends:
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            ok = False
            for _ in range(10):  # algumas câmeras demoram para entregar o 1º frame
                ok, _f = cap.read()
                if ok:
                    break
                time.sleep(0.1)
            if ok:
                return cap
        cap.release()
    return None


def list_cameras(max_index: int = 5) -> list[int]:
    found = []
    for i in range(max_index):
        cap = _open_index(i)
        if cap is not None:
            found.append(i)
            cap.release()
    return found


class CameraSource:
    def __init__(self, source=0, width: int = 960):
        self.requested = parse_source(source)
        self.width = width
        self.cap: Optional[cv2.VideoCapture] = None
        self.active_source: int | str | None = None
        self.is_file = False
        self.fps = 30.0
        self.error = ""
        self._frame: Optional[np.ndarray] = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def open(self) -> bool:
        """Abre a fonte. Para webcam: tenta o índice pedido e depois 0,1,2."""
        if isinstance(self.requested, int):
            for idx in dict.fromkeys([self.requested, 0, 1, 2]):
                cap = _open_index(idx)
                if cap is not None:
                    self.cap, self.active_source = cap, idx
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                    break
            if self.cap is None:
                self.error = "nenhuma webcam nos índices %s" % list(
                    dict.fromkeys([self.requested, 0, 1, 2]))
                return False
        else:
            cap = cv2.VideoCapture(self.requested)
            if not cap.isOpened():
                self.error = f"não foi possível abrir '{self.requested}'"
                return False
            self.cap, self.active_source = cap, self.requested
            self.is_file = not str(self.requested).lower().startswith(("rtsp://", "http://", "https://"))
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = fps if 1 < fps < 240 else 30.0
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        period = 1.0 / self.fps
        fails = 0
        while not self._stop.is_set():
            t0 = time.monotonic()
            ok, frame = self.cap.read()
            if not ok:
                if self.is_file:  # arquivo acabou: recomeça (loop)
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                fails += 1
                if fails > 50:
                    self.error = "câmera sem imagem"
                time.sleep(0.1)
                continue
            fails = 0
            self.error = ""
            if self.width and frame.shape[1] > self.width:
                h = int(frame.shape[0] * self.width / frame.shape[1])
                frame = cv2.resize(frame, (self.width, h), interpolation=cv2.INTER_AREA)
            with self._lock:
                self._frame = frame
            if self.is_file:  # arquivo: respeita a velocidade original
                time.sleep(max(0.0, period - (time.monotonic() - t0)))

    def read(self) -> Optional[np.ndarray]:
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self.cap is not None:
            self.cap.release()
