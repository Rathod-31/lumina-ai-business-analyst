@echo off
echo Starting Lumina Frontend Server...
echo Open browser at: http://localhost:3000/pages/auth.html
cd /d "%~dp0"
python -m http.server 3000
pause
