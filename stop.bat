@echo off
title AstraOps AI - Shutdown
color 0C

echo ============================================
echo       AstraOps AI - Stopping Services
echo ============================================
echo.

cd /d "%~dp0infra\docker"
docker-compose down
echo.
echo All services stopped.
pause
