@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0launcher.py"
    goto finished
)
where python >nul 2>nul
if not errorlevel 1 (
    python "%~dp0launcher.py"
    goto finished
)
echo Установите Python 3.12 с https://www.python.org/downloads/windows/
echo При установке включите Add python.exe to PATH.
pause
exit /b 1
:finished
set "BASKET_EXIT_CODE=%errorlevel%"
if not "%BASKET_EXIT_CODE%"=="0" pause
exit /b %BASKET_EXIT_CODE%
