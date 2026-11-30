@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_NO_INPUT=1"
set "PROJECT_PYTHON=%~dp0.venv\Scripts\python.exe"

if exist "%PROJECT_PYTHON%" goto dependencies

echo Creating the project Python environment...
py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    py -3.11 -X utf8 -m venv ".venv"
    goto environment_created
)
if exist "runtime\python\python.exe" (
    "runtime\python\python.exe" -X utf8 -m venv ".venv"
    goto environment_created
)
if exist "build\portable-runtime\python\python.exe" (
    "build\portable-runtime\python\python.exe" -X utf8 -m venv ".venv"
    goto environment_created
)
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 -m venv ".venv"
    goto environment_created
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 -m venv ".venv"
    goto environment_created
)
echo Python 3.10 or newer was not found. Python 3.11 is recommended.
goto failed

:environment_created
if errorlevel 1 goto failed
if not exist "%PROJECT_PYTHON%" goto failed

:dependencies
echo Checking and installing project and plugin dependencies...
"%PROJECT_PYTHON%" -X utf8 -m pip install -r requirements.txt
if errorlevel 1 goto failed
"%PROJECT_PYTHON%" -X utf8 -m pip check
if errorlevel 1 goto failed

echo Starting PluginManager...
"%PROJECT_PYTHON%" -X utf8 main.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Startup failed. See the error above.
pause
exit /b 1
