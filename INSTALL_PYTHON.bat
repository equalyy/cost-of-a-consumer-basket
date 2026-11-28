@echo off
REM Отдельная подготовка Python перед первым запуском; сайт здесь не открывается.
setlocal
REM Включаем UTF-8 для русских сообщений об установке.
chcp 65001 >nul
REM Определяем папку проекта по расположению батника.
cd /d "%~dp0"
REM Тот же помощник запускается с InstallOnly: проверит Python и установит его при необходимости.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0SETUP_WINDOWS.ps1" -InstallOnly
REM Даём прочитать сообщение об успехе или ошибке перед закрытием окна.
REM Запоминаем результат до pause, чтобы ожидание клавиши не изменило код завершения.
set "BASKET_EXIT_CODE=%errorlevel%"
pause
REM Передаём сохранённый результат установки.
exit /b %BASKET_EXIT_CODE%
