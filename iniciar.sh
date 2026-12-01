#!/usr/bin/env bash
# Salão
#   ./iniciar.sh            -> webcam
#   ./iniciar.sh demo       -> video sintetico (sem camera)
#   ./iniciar.sh desenhar   -> janela para desenhar as mesas com o mouse
set -e
cd "$(dirname "$0")"

PY=$(command -v python3 || command -v python || true)
[ -z "$PY" ] && { echo "Python não encontrado. Instale o Python 3.10+."; exit 1; }

if [ ! -x ".venv/bin/python" ]; then
  echo "Criando ambiente virtual..."
  "$PY" -m venv .venv
fi
if [ ! -f ".venv/.instalado" ]; then
  echo "Instalando dependências..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  touch .venv/.instalado
fi
[ -f .env ] || cp .env.example .env

case "$1" in
  desenhar) shift; exec .venv/bin/python tools/draw_zones.py "$@" ;;
  demo)
    .venv/bin/python tools/synthetic.py data/test_video.mp4 120
    exec .venv/bin/python -m app --source data/test_video.mp4 --detector synthetic \
         --tables config/tables_demo.json --no-persist ;;
  *) exec .venv/bin/python -m app "$@" ;;
esac
