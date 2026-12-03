@echo off
setlocal
set "ROOT=%~dp0"
set "EXE=%ROOT%flutter_ui\build\windows\x64\runner\Release\rei_ui.exe"
if not exist "%EXE%" (
  echo Rei Windows build not found at "%EXE%".
  echo Run "cd flutter_ui && flutter build windows" first.
  exit /b 1
)
start "" /D "%ROOT%" "%EXE%" %*
