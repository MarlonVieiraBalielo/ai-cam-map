"""Servidor FastAPI: painel do gerente, tela do garçom, API, vídeo MJPEG e WebSocket."""
from __future__ import annotations

import asyncio
import io
import socket
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import qrcode
from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .alerts import AlertManager
from .auth import COOKIE, DURACAO_S, PAGINAS, Auth
from .engine import Engine
from .history import History
from .runner import Runner

STATIC = Path(__file__).parent / "static"


def local_ip() -> str:
    """IP do PC na rede local (o truque do UDP não envia nenhum pacote)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


@dataclass
class Context:
    engine: Engine
    runner: Runner
    alerts: AlertManager
    history: History
    settings: dict
    port: int = 8000
    tables_path: Optional[Path] = None
    settings_path: Optional[Path] = None
    clock: Callable[[], float] = time.monotonic
    persist: bool = True
    clients: set = field(default_factory=set)
    ip: str = field(default_factory=local_ip)
    start_runner: bool = True
    # None = sem login (só nos testes antigos); o __main__ sempre liga.
    auth: Optional[Auth] = None
    # Integração com o app da equipe (None = desligada).
    integracao: Optional[object] = None

    @property
    def garcom_url(self) -> str:
        return f"http://{self.ip}:{self.port}/garcom"


def make_state(ctx: Context) -> dict:
    t = ctx.engine.timing
    return {
        "type": "state",
        "tables": ctx.engine.snapshot(ctx.clock()),
        "preset": ctx.settings["preset"],
        "timing": {"yellow": t.yellow_after_s, "red": t.red_after_s},
        "camera": ctx.runner.camera_status,
        "integracao": ctx.integracao.estado() if ctx.integracao else {"ligada": False},
        "server_time": time.time(),
    }


def create_app(ctx: Context) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if ctx.start_runner:
            ctx.runner.start()
        if ctx.integracao:
            ctx.integracao.start()
        task = asyncio.create_task(broadcaster())
        yield
        task.cancel()
        if ctx.integracao:
            ctx.integracao.stop()
        if ctx.start_runner:
            ctx.runner.stop()

    app = FastAPI(title="Salão", lifespan=lifespan)

    async def broadcaster() -> None:
        """A cada 0.5 s envia alertas novos e o estado das mesas a todos os clientes."""
        while True:
            try:
                await asyncio.sleep(0.5)
                fresh = ctx.alerts.drain()  # sem ninguém conectado, alertas velhos são descartados
                if not ctx.clients:
                    continue
                msgs = [{"type": "alert", **a} for a in fresh] + [make_state(ctx)]
                for ws in list(ctx.clients):
                    try:
                        for m in msgs:
                            await ws.send_json(m)
                    except Exception:
                        ctx.clients.discard(ws)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[websocket] falha no envio: {exc!r}")

    auth = ctx.auth

    @app.middleware("http")
    async def exigir_login(request: Request, call_next):
        if auth is None:
            return await call_next(request)
        caminho = request.url.path
        exigido = Auth.exige(caminho)
        papel = auth.ler_sessao(request.cookies.get(COOKIE))
        if Auth.permite(papel, exigido):
            return await call_next(request)
        if caminho in PAGINAS and papel is None:
            destino = "/entrar" if caminho == "/" else f"/entrar?volta={caminho}"
            return RedirectResponse(destino, status_code=303)
        status = 401 if papel is None else 403
        return JSONResponse({"erro": "faça login" if status == 401 else "sem permissão"}, status_code=status)

    @app.get("/entrar")
    def entrar_pagina():
        return FileResponse(STATIC / "entrar.html")

    @app.post("/api/entrar")
    def entrar(request: Request, body: dict = Body(default={})):
        if auth is None:
            raise HTTPException(404)
        ip = request.client.host if request.client else "?"
        if not auth.pode_tentar(ip):
            return JSONResponse({"erro": "muitas tentativas. Aguarde um minuto."}, status_code=429)
        papel = auth.papel_do_pin(str(body.get("pin", "")))
        if papel is None:
            return JSONResponse({"erro": "PIN incorreto"}, status_code=401)
        resposta = JSONResponse({"papel": papel, "ir": "/" if papel == "gerente" else "/garcom"})
        resposta.set_cookie(COOKIE, auth.criar_sessao(papel), max_age=DURACAO_S,
                            httponly=True, samesite="lax", path="/")
        return resposta

    @app.post("/api/sair")
    def sair():
        resposta = JSONResponse({"ok": True})
        resposta.delete_cookie(COOKIE, path="/")
        return resposta

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/garcom")
    def garcom():
        return FileResponse(STATIC / "garcom.html")

    @app.get("/manifest.webmanifest")
    def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/api/state")
    def api_state():
        return make_state(ctx)

    @app.get("/api/info")
    def api_info():
        return {"garcom_url": ctx.garcom_url, "ip": ctx.ip, "port": ctx.port,
                "presets": list(ctx.settings["presets"]), "preset": ctx.settings["preset"]}

    def _table(table_id: str) -> str:
        if table_id not in ctx.engine.machines:
            raise HTTPException(404, f"mesa não encontrada: {table_id}")
        return table_id

    @app.post("/api/tables/{table_id}/atendi")
    def atendi(table_id: str):
        _table(table_id)
        done = ctx.engine.attend(table_id, ctx.clock())
        return {"ok": done, "tables": ctx.engine.snapshot(ctx.clock())}

    @app.post("/api/tables/{table_id}/simular")
    def simular(table_id: str, body: dict = Body(default={})):
        _table(table_id)
        value = ctx.engine.sim_set(table_id, body.get("on"), ctx.clock())
        return {"ok": True, "simulated": value}

    @app.post("/api/tables/{table_id}/avancar")
    def avancar(table_id: str, body: dict = Body(default={})):
        _table(table_id)
        try:
            seconds = float(body.get("seconds", 30))
        except (TypeError, ValueError):
            raise HTTPException(400, "informe um tempo válido em segundos")
        if not 0 < seconds <= 3600:
            raise HTTPException(400, "use um valor entre 0 e 3600 segundos")
        ctx.engine.sim_advance(table_id, seconds, ctx.clock())
        return {"ok": True}

    @app.post("/api/tables/{table_id}/resetar")
    def resetar(table_id: str):
        _table(table_id)
        ctx.engine.reset_table(table_id)
        return {"ok": True}

    @app.get("/api/tables")
    def get_tables():
        return {"tables": [t.to_dict() for t in ctx.engine.tables]}

    @app.put("/api/tables")
    def put_tables(body: dict = Body(...)):
        tables = config.tables_from_list(body.get("tables", []))
        ctx.engine.set_tables(tables)
        if ctx.persist:
            config.save_tables(tables, ctx.tables_path)
        return {"ok": True, "tables": [t.to_dict() for t in tables]}

    @app.post("/api/preset")
    def set_preset(body: dict = Body(...)):
        name = body.get("name")
        try:
            timing = config.timing_for(ctx.settings, name)
        except KeyError as exc:
            raise HTTPException(400, str(exc))
        ctx.settings["preset"] = name
        ctx.engine.set_timing(timing)
        if ctx.persist:
            config.save_preset_choice(name, ctx.settings_path)
        return {"ok": True, "preset": name}

    @app.get("/api/historico")
    def historico(limit: int = 50):
        return {"visitas": ctx.history.recent(min(max(limit, 1), 500))}

    @app.get("/api/snapshot.jpg")
    def snapshot_jpg():
        if not ctx.runner.raw_jpeg:
            raise HTTPException(503, "imagem indisponível")
        return Response(ctx.runner.raw_jpeg, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})

    @app.get("/qr.png")
    def qr_png():
        img = qrcode.make(ctx.garcom_url)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return Response(buf.getvalue(), media_type="image/png")

    @app.get("/video")
    async def video():
        async def gen():
            last = 0
            while True:
                fid = await asyncio.to_thread(ctx.runner.wait_frame, last, 2.0)
                if fid == last or not ctx.runner.jpeg:
                    await asyncio.sleep(0.05)
                    continue
                last = fid
                data = ctx.runner.jpeg
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        # O middleware HTTP não vê o WebSocket: confere o cookie aqui.
        if auth is not None and auth.ler_sessao(websocket.cookies.get(COOKIE)) is None:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        ctx.clients.add(websocket)
        try:
            await websocket.send_json(make_state(ctx))
            while True:
                await websocket.receive_text()  # mantém a conexão; cliente pode mandar "ping"
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            ctx.clients.discard(websocket)

    return app
