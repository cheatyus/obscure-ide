@echo off
setlocal
pushd "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 app\editor.py %*
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Instale o Python 3 com Tcl/Tk antes de abrir o Obscure.
    popd
    pause
    exit /b 1
  )
  python app\editor.py %*
)
set "obscure_exit=%errorlevel%"
popd
if not "%obscure_exit%"=="0" pause
exit /b %obscure_exit%
