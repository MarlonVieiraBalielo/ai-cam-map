"""Valida um servidor JÁ RODANDO (HTTP + WebSocket + simulação + 'Atendi').
Uso: python tools/validate_live.py [porta] [id_da_mesa]
"""
import asyncio
import json
import sys
import time

import requests
import websockets

PORT = sys.argv[1] if len(sys.argv) > 1 else "8000"
TABLE = sys.argv[2] if len(sys.argv) > 2 else "mesa-3"
BASE = f"http://127.0.0.1:{PORT}"


def ok(msg):
    print("OK  ", msg)


async def main():
    for path in ("/", "/garcom", "/api/state", "/api/historico", "/qr.png", "/api/snapshot.jpg"):
        r = requests.get(BASE + path, timeout=5)
        assert r.status_code == 200, (path, r.status_code)
    ok("rotas GET")

    r = requests.get(BASE + "/video", stream=True, timeout=10)
    chunk = next(r.iter_content(4096))
    assert b"--frame" in chunk and r.headers["content-type"].startswith("multipart")
    r.close()
    ok("stream MJPEG /video")

    tables = requests.get(BASE + "/api/state").json()["tables"]
    assert TABLE in [t["id"] for t in tables]
    requests.post(f"{BASE}/api/tables/{TABLE}/resetar")

    alerts = []
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws") as ws:
        requests.post(f"{BASE}/api/tables/{TABLE}/simular", json={"on": True})
        t0 = time.time()
        while time.time() - t0 < 10:  # espera ocupar (debounce 3 s)
            st = requests.get(BASE + "/api/state").json()["tables"]
            if next(t for t in st if t["id"] == TABLE)["state"] == "aguardando":
                break
            time.sleep(0.3)
        else:
            raise SystemExit("mesa não ficou ocupada")
        ok("mesa simulada virou ocupada (debounce)")
        requests.post(f"{BASE}/api/tables/{TABLE}/avancar", json={"seconds": 25})
        requests.post(f"{BASE}/api/tables/{TABLE}/avancar", json={"seconds": 25})
        t0 = time.time()
        while time.time() - t0 < 8 and len(alerts) < 2:
            m = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if m["type"] == "alert" and m["table_id"] == TABLE:
                alerts.append(m)
    assert [a["level"] for a in alerts] == ["amarelo", "vermelho"], alerts
    ok(f"alertas via WebSocket: {[a['message'] for a in alerts]}")

    r = requests.post(f"{BASE}/api/tables/{TABLE}/atendi").json()
    assert r["ok"] and next(t for t in r["tables"] if t["id"] == TABLE)["state"] == "atendida"
    ok("'Atendi' -> ATENDIDA")
    requests.post(f"{BASE}/api/tables/{TABLE}/simular", json={"on": False})
    requests.post(f"{BASE}/api/tables/{TABLE}/resetar")
    print("TUDO OK")


asyncio.run(main())
