@echo off
title SolarSaathi AI
cd /d "%~dp0"

if not exist "myenv\Scripts\python.exe" (
  echo First run: creating myenv and installing packages. This takes a few minutes...
  python -m venv myenv
  if errorlevel 1 goto failed
)
if not exist "myenv\installed.txt" (
  "myenv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  echo ok> "myenv\installed.txt"
)

echo Starting API and the app...
start "SolarSaathi API" /D "%~dp0api" cmd /k ""%~dp0myenv\Scripts\python.exe" -m uvicorn main:app --port 8000"
timeout /t 6 /nobreak >nul
"myenv\Scripts\python.exe" -m streamlit run app.py
pause
exit /b

:failed
echo.
echo Setup failed. Please send a screenshot of this window.
pause
