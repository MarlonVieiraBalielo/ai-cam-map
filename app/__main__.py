"""Ponto de entrada: python -m app  (use --help para as opções)."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import config
from .alerts import AlertManager, TelegramSender
from .auth import Auth, garantir_segredos
from .camera import CameraSource, list_cameras
from .detector import build_detector
from .engine import Engine
from .history import History
from .integracao import Sincronizador
from .runner import Runner
from .server import Context, create_app


def print_qr(url: str) -> None:
    """QR code no terminal (ASCII) — falha em silêncio se o console não suportar."""
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.make()
        qr.print_ascii(invert=True)
    except Exception:
        pass


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):  # evita erro de acento/QR no console do Windows
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Monitor de mesas de restaurante com IA")
    ap.add_argument("--source", help="webcam (0,1..), arquivo de vídeo ou URL RTSP/IP")
    ap.add_argument("--detector", choices=["yolo", "synthetic", "none"], help="padrão: settings.yaml")
    ap.add_argument("--preset", help="demo | restaurante (padrão: settings.yaml)")
    ap.add_argument("--tables", help="arquivo de mesas (padrão: config/tables.json)")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true", help="não abre o navegador")
    ap.add_argument("--no-persist", action="store_true", help="não grava alterações em config/")
    ap.add_argument("--list-cameras", action="store_true", help="lista webcams disponíveis e sai")
    args = ap.parse_args(argv)

    config.load_env()

    if args.list_cameras:
        cams = list_cameras()
        print("Câmeras disponíveis:", cams if cams else "nenhuma encontrada")
        return

    settings = config.load_settings()
    if args.preset:
        settings["preset"] = args.preset
    port = args.port or settings["server"]["port"]
    tables_path = Path(args.tables) if args.tables else config.TABLES_PATH
    tables = config.load_tables(tables_path)

    telegram = None
    creds = config.telegram_credentials()
    if creds:
        telegram = TelegramSender(*creds)
    alerts = AlertManager(telegram)
    db_path = Path(settings["history_db"])
    history = History(db_path if db_path.is_absolute() else config.ROOT / db_path)

    engine = Engine(tables, config.timing_for(settings), listeners=[alerts.handle, history.handle])

    source = args.source if args.source is not None else settings["camera"]["source"]
    camera = CameraSource(source, settings["camera"]["width"])
    if not camera.open():
        print(f"[aviso] {camera.error}. A simulação está disponível no painel.")
        print("Câmeras encontradas:", list_cameras() or "nenhuma")
        camera = None

    print("Carregando detector...")
    detector = build_detector(settings, args.detector)
    runner = Runner(engine, camera, detector, settings["camera"]["process_fps"])

    criados = garantir_segredos(config.ROOT / ".env", dict(os.environ))
    os.environ.update(criados)
    auth = Auth(os.environ["PIN_GERENTE"].strip(), os.environ["PIN_GARCOM"].strip(),
                os.environ["SESSAO_SEGREDO"].strip())

    integracao = Sincronizador(os.environ.get("INTEGRACAO_URL", "").strip(),
                               os.environ.get("INTEGRACAO_CHAVE", "").strip(), engine)
    engine.listeners.append(integracao.handle)

    ctx = Context(engine, runner, alerts, history, settings, port=port, tables_path=tables_path,
                  persist=not args.no_persist, auth=auth, integracao=integracao)
    app = create_app(ctx)

    bar = "-" * 32
    print(f"\nSALÃO\n{bar}\nPreset: {settings['preset']}")
    print(f"Painel do gerente: http://localhost:{port}/")
    print(f"Tela do garçom: {ctx.garcom_url} (mesmo Wi-Fi)")
    print(f"Telegram: {'ligado' if telegram else 'desligado'}")
    print(f"App da equipe: {'ligado (' + integracao.url + ')' if integracao.ligada else 'desligado'}")
    if criados:
        print(f"PIN do gerente: {auth.pin_gerente} (salvo no .env)")
        print(f"PIN do garçom: {auth.pin_garcom}")
    else:
        print("Acesso por PIN ativo (.env)")
    if not tables:
        print("Nenhuma mesa cadastrada. Abra Mapear mesas no painel.")
    print(f"{bar}\n")
    print_qr(ctx.garcom_url)

    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(2.5), webbrowser.open(f"http://localhost:{port}/")),
                         daemon=True).start()

    import uvicorn
    uvicorn.run(app, host=settings["server"]["host"], port=port, log_level="warning")


if __name__ == "__main__":
    main()
