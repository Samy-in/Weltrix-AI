@echo off
title AstraOps AI - Launcher
color 0A

echo ============================================
echo       AstraOps AI - Starting Services
echo ============================================
echo.

:: Check if Docker is running
docker info >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Docker is not running. Please start Docker Desktop first.
    pause
    exit /b 1
)

echo [1/3] Starting backend services (API + Prometheus + Grafana + ML Scraper)...
cd /d "%~dp0infra\docker"
docker-compose up --build -d
if %errorlevel% neq 0 (
    echo [ERROR] Docker Compose failed. Check the logs above.
    pause
    exit /b 1
)

echo.
echo [2/3] Installing frontend dependencies...
cd /d "%~dp0frontend"
call npm install >nul 2>&1

echo.
echo [3/3] Starting frontend dev server...
echo.
echo ============================================
echo   Services Running:
echo   - API:        http://localhost:8000
echo   - Dashboard:  http://localhost:5173
echo   - Prometheus: http://localhost:9090
echo   - Grafana:    http://localhost:3000
echo ============================================
echo.
echo   To trigger anomalies, open another terminal:
echo     curl http://localhost:8000/simulate-load
echo     curl http://localhost:8000/simulate-error
echo.
echo   Press Ctrl+C to stop the frontend server.
echo   Run 'stop.bat' to shut down all services.
echo ============================================
echo.

start "" http://localhost:5173
npm run dev
