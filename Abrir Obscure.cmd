@echo off
setlocal
pushd "%~dp0"
if exist "dist\Obscure\Obscure.exe" (
  start "" "dist\Obscure\Obscure.exe" %*
  popd
  exit /b 0
)
echo O executavel nao esta neste pacote de fonte. Veja README.md para compilar.
popd
pause
exit /b 1
