@echo off
REM Подготовка и запуск сайта. Переменные действуют только внутри этого батника.
setlocal
REM Включаем UTF-8, чтобы русские сообщения помощника отображались правильно.
chcp 65001 >nul
REM Переходим в папку самого проекта, даже если батник открыт через ярлык.
cd /d "%~dp0"
REM PowerShell проверит или установит Python и передаст управление launcher.py.
REM Параметр ExecutionPolicy действует только для этого процесса PowerShell.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0SETUP_WINDOWS.ps1"
REM Сохраняем результат запуска; при ошибке окно ждёт нажатия клавиши для чтения сообщения.
set "BASKET_EXIT_CODE=%errorlevel%"
if not "%BASKET_EXIT_CODE%"=="0" pause
REM Возвращаем код вызывающему процессу, не закрывая другие окна терминала.
exit /b %BASKET_EXIT_CODE%
