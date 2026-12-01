"""Carrega settings.yaml, tables.json e .env (sem segredos no código)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import yaml

from .geometry import Table, slugify
from .mesa import Timing

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "config" / "settings.yaml"
TABLES_PATH = ROOT / "config" / "tables.json"

DEFAULTS: dict = {
    "preset": "demo",
    "presets": {
        "demo": {"yellow_after_s": 20, "red_after_s": 40, "occupy_after_s": 3, "free_after_s": 5},
        "restaurante": {"yellow_after_s": 180, "red_after_s": 300, "occupy_after_s": 15, "free_after_s": 60},
    },
    "revisit_after_s": 0,
    "reminder_every_s": 0,
    "camera": {"source": 0, "process_fps": 6, "width": 960},
    "detector": {"kind": "yolo", "model": "yolov8n.pt", "conf": 0.35, "imgsz": 640},
    "server": {"host": "0.0.0.0", "port": 8000},
    "history_db": "data/history.db",
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_settings(path: Path | None = None) -> dict:
    path = Path(path or SETTINGS_PATH)
    data = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return _merge(DEFAULTS, data)


def timing_for(settings: dict, preset: str | None = None) -> Timing:
    name = preset or settings["preset"]
    presets = settings["presets"]
    if name not in presets:
        raise KeyError(f"preset inválido: {name} (opções: {', '.join(presets)})")
    p = presets[name]
    return Timing(
        yellow_after_s=float(p["yellow_after_s"]),
        red_after_s=float(p["red_after_s"]),
        occupy_after_s=float(p.get("occupy_after_s", 15)),
        free_after_s=float(p.get("free_after_s", 60)),
        revisit_after_s=float(p.get("revisit_after_s", settings.get("revisit_after_s", 0))),
        reminder_every_s=float(p.get("reminder_every_s", settings.get("reminder_every_s", 0))),
    )


def save_preset_choice(name: str, path: Path | None = None) -> None:
    """Grava só a linha 'preset:' do YAML (preserva comentários do arquivo)."""
    path = Path(path or SETTINGS_PATH)
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(r"(?m)^preset:.*$", f"preset: {name}", text, count=1)
    if n:
        path.write_text(new, encoding="utf-8")


def load_tables(path: Path | None = None) -> list[Table]:
    path = Path(path or TABLES_PATH)
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return tables_from_list(raw.get("tables", []))


def tables_from_list(items: list[dict]) -> list[Table]:
    """Valida/normaliza uma lista vinda do JSON ou da API (gera ids ausentes)."""
    tables: list[Table] = []
    for it in items:
        poly = [(float(x), float(y)) for x, y in it.get("polygon", [])]
        if len(poly) < 3:
            continue
        poly = [(min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) for x, y in poly]
        name = str(it.get("name") or f"Mesa {len(tables) + 1}").strip()[:40]
        tid = str(it.get("id") or slugify(name, [t.id for t in tables]))
        if tid in [t.id for t in tables]:
            tid = slugify(name, [t.id for t in tables])
        try:
            mesa = int(it["mesa"]) if it.get("mesa") not in (None, "") else None
        except (TypeError, ValueError):
            mesa = None
        if mesa is not None and not 1 <= mesa <= 999:
            mesa = None
        tables.append(Table(tid, name, poly, mesa))
    return tables


def save_tables(tables: list[Table], path: Path | None = None) -> None:
    path = Path(path or TABLES_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"tables": [t.to_dict() for t in tables]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:  # pragma: no cover
        pass


def telegram_credentials() -> tuple[str, str] | None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    return (token, chat) if token and chat else None
