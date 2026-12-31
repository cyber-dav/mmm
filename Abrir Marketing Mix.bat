@echo off
rem Opens the application. Everything it needs is kept inside this folder.
setlocal
chcp 65001 >nul
title Marketing Mix
cd /d "%~dp0"
set "TOOLS=%cd%\.tools"
set "UV_ARCH=x86_64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "UV_ARCH=aarch64"
set "UV_URL=https://github.com/astral-sh/uv/releases/download/0.11.32/uv-%UV_ARCH%-pc-windows-msvc.zip"
set "UV_CACHE_DIR=%TOOLS%\cache"
set "UV_PYTHON_INSTALL_DIR=%TOOLS%\python"
set "UV_PYTHON_INSTALL_REGISTRY=0"
set "UV_PYTHON_INSTALL_BIN=0"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_LINK_MODE=copy"

if not exist "%TOOLS%\uv.exe" (
  echo Preparando la aplicación. Solo pasa la primera vez y tarda unos minutos.
  if not exist "%TOOLS%" mkdir "%TOOLS%"
  "%SystemRoot%\System32\curl.exe" -fL --retry 3 -o "%TOOLS%\uv.zip" "%UV_URL%" || goto :failed
  "%SystemRoot%\System32\tar.exe" -xf "%TOOLS%\uv.zip" -C "%TOOLS%" || goto :failed
  del "%TOOLS%\uv.zip"
)
"%TOOLS%\uv.exe" sync --frozen --no-dev --python 3.13 || goto :failed
"%TOOLS%\uv.exe" run --frozen --no-dev --no-sync mmm app %* || goto :failed
exit /b 0

:failed
echo.
echo No se ha podido abrir. Haz una foto de esta ventana y enséñasela a Claude.
if not defined CI pause
exit /b 1
