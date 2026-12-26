@echo off
title Weltrix AI - Shutdown
color 0C

echo ============================================
echo       Weltrix AI - Stopping Services
echo ============================================
echo.

cd /d "%~dp0infra\docker"
docker-compose down
echo.
echo All services stopped.
pause
