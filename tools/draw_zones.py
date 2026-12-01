"""Desenhe as mesas com o mouse sobre a imagem da câmera e salve em config/tables.json.

Uso:  python tools/draw_zones.py [--source 0|arquivo|rtsp://...]

Teclas (com a janela em foco):
  clique esquerdo ... adiciona ponto do polígono
  ENTER ............. fecha o polígono e pede o nome no terminal
  U ................. desfaz último ponto
  D ................. apaga a última mesa
  S ................. salva em config/tables.json
  Q / ESC ........... sai (pergunta se há alterações não salvas)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from app import config  # noqa: E402
from app.camera import CameraSource  # noqa: E402
from app.geometry import Table, slugify  # noqa: E402

WIN = "Desenhar mesas  [clique=ponto  ENTER=fechar  U=desfazer  D=apagar mesa  S=salvar  Q=sair]"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None)
    ap.add_argument("--tables", default=None, help="arquivo de saída (padrão config/tables.json)")
    args = ap.parse_args()

    settings = config.load_settings()
    src = args.source if args.source is not None else settings["camera"]["source"]
    out_path = Path(args.tables) if args.tables else config.TABLES_PATH
    cam = CameraSource(src, settings["camera"]["width"])
    if not cam.open():
        sys.exit(f"Erro: {cam.error}")
    print("Aguardando imagem da câmera...")
    frame = None
    for _ in range(100):
        frame = cam.read()
        if frame is not None:
            break
        time.sleep(0.1)
    if frame is None:
        sys.exit("Erro: a câmera não enviou imagem.")

    tables = config.load_tables(out_path)
    cur: list[tuple[int, int]] = []
    dirty = False
    h, w = frame.shape[:2]

    def on_mouse(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            cur.append((x, y))

    cv2.namedWindow(WIN)
    cv2.setMouseCallback(WIN, on_mouse)
    while True:
        live = cam.read()
        img = (live if live is not None else frame).copy()
        for t in tables:
            pts = np.array([[int(x * w), int(y * h)] for x, y in t.polygon], np.int32)
            cv2.polylines(img, [pts], True, (80, 190, 60), 3)
            cv2.putText(img, t.name, tuple(pts[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        for p in cur:
            cv2.circle(img, p, 5, (0, 215, 255), -1)
        if len(cur) > 1:
            cv2.polylines(img, [np.array(cur, np.int32)], False, (0, 215, 255), 2)
        cv2.imshow(WIN, img)
        k = cv2.waitKey(30) & 0xFF
        if k == 13 and len(cur) >= 3:  # ENTER
            default = f"Mesa {len(tables) + 1}"
            name = input(f"Nome da mesa [{default}]: ").strip() or default
            tables.append(Table(slugify(name, [t.id for t in tables]), name,
                                [(x / w, y / h) for x, y in cur]))
            cur.clear()
            dirty = True
        elif k in (ord("u"), ord("U")) and cur:
            cur.pop()
        elif k in (ord("d"), ord("D")) and tables:
            print("Apagada:", tables.pop().name)
            dirty = True
        elif k in (ord("s"), ord("S")):
            config.save_tables(tables, out_path)
            dirty = False
            print(f"Salvo {len(tables)} mesa(s) em {out_path}")
        elif k in (ord("q"), ord("Q"), 27):
            if dirty and input("Há alterações não salvas. Salvar? [S/n] ").strip().lower() != "n":
                config.save_tables(tables, out_path)
                print("Salvo.")
            break
    cam.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
