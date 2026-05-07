@echo off
REM ─────────────────────────────────────────────────────────────────────
REM   CoherentConnect — one-click launcher
REM
REM   What this does:
REM     1. Kills any process holding port 8000 (backend) or 3000 (frontend)
REM     2. Starts the FastAPI backend in a new window
REM     3. Starts the Next.js frontend in a new window
REM     4. Waits for the backend to respond on /health
REM     5. Opens http://localhost:3000 in the default browser
REM
REM   Usage:
REM     Double-click this file, or run from a terminal:
REM       start_all.bat
REM
REM   To stop everything: close both terminal windows that pop up.
REM ─────────────────────────────────────────────────────────────────────

setlocal enabledelayedexpansion

REM Resolve project root to wherever this .bat lives (works no matter where it's run from)
set "PROJECT_ROOT=%~dp0"
set "PROJECT_ROOT=%PROJECT_ROOT:~0,-1%"

echo.
echo ============================================================
echo   CoherentConnect Launcher
echo   Project root: %PROJECT_ROOT%
echo ============================================================
echo.

REM ─── Step 1: Kill anything on ports 8000 and 3000 ──────────────────
echo [1/5] Killing any process on ports 8000 and 3000...

REM Kill ALL node processes — Next.js dev server spawns dozens of workers and
REM port-only kills leave orphans that accumulate to GB of RAM over restarts.
taskkill /F /IM node.exe >nul 2>&1
taskkill /F /IM node >nul 2>&1

REM Kill all Python/uvicorn processes
taskkill /F /IM python.exe >nul 2>&1
taskkill /F /IM python3.exe >nul 2>&1
taskkill /F /IM python3.12.exe >nul 2>&1

REM Brief pause for OS to release ports
timeout /t 2 /nobreak >nul

REM Verify ports are free (belt-and-suspenders)
for %%P in (8000 3000) do (
    for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":%%P " ^| findstr "LISTENING" 2^>nul') do (
        echo     Force-killing PID %%I still on port %%P
        taskkill /F /T /PID %%I >nul 2>&1
    )
)

REM If port 8000 is still occupied by a ghost process, wait for OS to release it
for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING" 2^>nul') do (
    echo     Port 8000 still held by PID %%I - waiting for OS release...
    timeout /t 3 /nobreak >nul
)

timeout /t 2 /nobreak >nul

REM ─── Step 2: Start backend in a new window ─────────────────────────
echo [2/5] Starting backend (uvicorn) on port 8000...
start "CoherentConnect Backend" cmd /k "cd /d "%PROJECT_ROOT%" && python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

REM ─── Step 3: Start frontend in a new window ────────────────────────
echo [3/5] Starting frontend (npm run dev) on port 3000...
start "CoherentConnect Frontend" cmd /k "cd /d %PROJECT_ROOT%\frontend && npm run dev"

REM ─── Step 4: Poll backend /health until it responds (max 60 seconds) ──
echo [4/5] Waiting for backend to be ready...
set RETRIES=0
:WAIT_BACKEND
    set /a RETRIES+=1
    if !RETRIES! gtr 60 (
        echo     ERROR: Backend did not start within 60 seconds.
        echo     Check the "CoherentConnect Backend" window for errors.
        goto :OPEN_BROWSER_ANYWAY
    )
    REM curl is built into Windows 10+ — use it to probe /health
    curl -s -o nul -w "%%{http_code}" --max-time 2 http://localhost:8000/health 2>nul | findstr /b "200" >nul 2>&1
    if errorlevel 1 (
        timeout /t 1 /nobreak >nul
        goto :WAIT_BACKEND
    )
echo     Backend is up.

REM ─── Step 5: Open browser ──────────────────────────────────────────
:OPEN_BROWSER_ANYWAY
echo [5/5] Opening http://localhost:3000 ...
timeout /t 2 /nobreak >nul
start "" "http://localhost:3000"

echo.
echo ============================================================
echo   Done. Two terminal windows are now running:
echo     - "CoherentConnect Backend"  (uvicorn, port 8000)
echo     - "CoherentConnect Frontend" (npm run dev, port 3000)
echo.
echo   To stop everything: close both windows.
echo ============================================================
echo.
endlocal
