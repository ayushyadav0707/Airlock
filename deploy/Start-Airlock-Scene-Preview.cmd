@echo off
cd /d "%~dp0.."
echo Airlock scene preview opens at http://127.0.0.1:8003/
echo Keep this window open while testing. Press Ctrl+C to stop the preview.
".venv\Scripts\python.exe" -m scripts.scene_preview_site
if errorlevel 1 pause
