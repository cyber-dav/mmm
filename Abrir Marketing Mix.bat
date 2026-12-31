@echo off
rem Opens the application. Everything it needs is kept inside this folder.
setlocal
chcp 65001 >nul
title Marketing Mix
cd /d "%~dp0"
set "TOOLS=%cd%\.tools"
set "UV_UNMANAGED_INSTALL=%TOOLS%"
set "UV_CACHE_DIR=%TOOLS%\cache"
set "UV_PYTHON_INSTALL_DIR=%TOOLS%\python"
set "UV_PYTHON_INSTALL_REGISTRY=0"
set "UV_PYTHON_INSTALL_BIN=0"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_LINK_MODE=copy"

if not exist "%TOOLS%\uv.exe" (
  echo Preparando la aplicación. Solo pasa la primera vez y tarda unos minutos.
  powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; irm https://astral.sh/uv/0.11.32/install.ps1 | iex" || goto :failed
)
"%TOOLS%\uv.exe" sync --frozen --no-dev --python 3.13 || goto :failed
"%TOOLS%\uv.exe" run --frozen --no-dev --no-sync mmm app %* || goto :failed
exit /b 0

:failed
echo.
echo No se ha podido abrir. Haz una foto de esta ventana y enséñasela a Claude.
if not defined CI pause
exit /b 1
