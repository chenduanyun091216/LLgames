@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "game_python=.venv\Scripts\python.exe"

if not exist "%game_python%" (
    py -3.12 -m venv .venv || goto :done
)
"%game_python%" -m pip --disable-pip-version-check install -r requirements.txt "Nuitka==4.4" || goto :done
"%game_python%" -m pc.build_desktop --output-dir dist %*

:done
set "build_status=%errorlevel%"
popd
exit /b %build_status%
