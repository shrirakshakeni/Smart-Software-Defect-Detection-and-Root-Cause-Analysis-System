@echo off
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY (
  python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/
  pause
  exit /b 1
)
%PY% -c "import streamlit, sklearn, plotly, fpdf, pyflakes, radon, pandas, xgboost" >nul 2>nul
if errorlevel 1 (
  echo Installing required packages...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Package installation failed.
    pause
    exit /b 1
  )
)
%PY% -m streamlit run app.py
pause
