@echo off
rem Salão
rem Uso: iniciar.bat            -> webcam
rem      iniciar.bat demo       -> video sintetico (sem camera)
rem      iniciar.bat desenhar   -> janela para desenhar as mesas com o mouse
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1

set PY=
where py >nul 2>nul && set PY=py
if "%PY%"=="" where python >nul 2>nul && set PY=python
if "%PY%"=="" (
  echo Python não encontrado. Instale o Python 3.10+ em https://www.python.org/downloads/ e marque "Add to PATH".
  pause & exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual...
  %PY% -m venv .venv || (echo Não foi possível criar o ambiente. & pause & exit /b 1)
)
if not exist ".venv\.instalado" (
  echo Instalando dependências...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Falha ao instalar as dependências. & pause & exit /b 1)
  echo ok > ".venv\.instalado"
)
if not exist ".env" copy ".env.example" ".env" >nul

if /i "%1"=="desenhar" (
  ".venv\Scripts\python.exe" tools\draw_zones.py %2 %3
  goto :fim
)
if /i "%1"=="demo" (
  ".venv\Scripts\python.exe" tools\synthetic.py data\test_video.mp4 120
  ".venv\Scripts\python.exe" -m app --source data\test_video.mp4 --detector synthetic --tables config\tables_demo.json --no-persist
  goto :fim
)
".venv\Scripts\python.exe" -m app %*
:fim
pause
