@echo off
setlocal
pushd "%~dp0"
if "%~1"=="" if exist "dist\Obscure\Obscure.exe" (
  start "" "dist\Obscure\Obscure.exe"
  popd
  exit /b 0
)
py -3 -B -c "import tkinter" >nul 2>&1
if not errorlevel 1 goto usepy
python -B -c "import tkinter" >nul 2>&1
if not errorlevel 1 goto usepython
echo Nao encontrei um Python 3 com Tcl/Tk. Revise a instalacao e o PATH.
popd
pause
exit /b 1
:usepy
py -3 -B app\editor.py %*
goto finished
:usepython
python -B app\editor.py %*
:finished
set "obscure_exit=%errorlevel%"
popd
if not "%obscure_exit%"=="0" pause
exit /b %obscure_exit%
