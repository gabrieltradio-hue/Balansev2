@echo off
REM Builds Balanse into dist\Balanse (PyInstaller), then the setup file installer_output\BalanseSetup.exe (Inno Setup).
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller pywebview
if errorlevel 1 goto :fail

REM The installed app gets only the public settings from .env (never the secret service_role key)
python scripts\make_build_env.py
if errorlevel 1 goto :fail

REM app.py and the balanse folder are added as files, so PyInstaller does not see what they import.
REM --hidden-import app and --collect-submodules balanse make it read that code and bundle its libraries
REM (dotenv, sqlite3, Pillow, supabase); plotly loads parts of itself at run time, so it is collected whole.
REM To see errors while testing, build with --console instead of --windowed.
python -m PyInstaller --noconfirm --windowed --name Balanse --icon assets\balanse.ico ^
  --paths . --hidden-import app --collect-submodules balanse ^
  --collect-all streamlit --copy-metadata streamlit ^
  --collect-all plotly --collect-all supabase --hidden-import dotenv ^
  --add-data "app.py;." --add-data "balanse;balanse" --add-data ".streamlit;.streamlit" --add-data "assets;assets" --add-data "build_env\.env;." ^
  run_balanse.py
if errorlevel 1 goto :fail

REM Inno Setup installs to Program Files ("for all users") or to the user's own folder ("for me only")
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
  echo Inno Setup 6 is not installed. Install it from https://jrsoftware.org/isinfo.php and run this file again.
  goto :fail
)
%ISCC% installer.iss
if errorlevel 1 goto :fail

echo.
echo Done: installer_output\BalanseSetup.exe
goto :eof

:fail
echo Build stopped with an error.
exit /b 1
