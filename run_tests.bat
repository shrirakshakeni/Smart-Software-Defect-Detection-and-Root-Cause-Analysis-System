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
set PYTHONIOENCODING=utf-8
set FAILED=0
%PY% -m pytest tests -q -p no:warnings || set FAILED=1
for %%T in (smoke_test test_c_analyzer test_javascript_analyzer test_python_multistage test_nlp_ml) do (
  echo.
  echo ==== %%T
  %PY% tests\%%T.py || set FAILED=1
)
echo.
if "%FAILED%"=="0" (echo ALL TESTS PASSED) else (echo SOME TESTS FAILED)
exit /b %FAILED%
