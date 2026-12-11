@echo off
setlocal EnableExtensions

rem ---------------------------------------------------------------
rem Drag one or more MP4 files onto this file to convert them to MP3
rem next to the source files.
rem
rem Keep this file and mp4_to_mp3.py in the same folder.
rem NOTE: capture the script folder BEFORE any shift, because SHIFT
rem also moves %0 and %~dp0 would then point at the dragged file.
rem ---------------------------------------------------------------
set "SCRIPT_DIR=%~dp0"
set "SCRIPT_NAME=mp4_to_mp3.py"

if "%~1"=="" (
    echo.
    echo   Usage: drag one or more MP4 files onto convert.bat
    echo   The MP3 files are written next to the source MP4 files.
    echo.
    pause
    exit /b 1
)

if not exist "%SCRIPT_DIR%%SCRIPT_NAME%" (
    echo.
    echo   ERROR: %SCRIPT_NAME% was not found in the folder of convert.bat
    echo          "%SCRIPT_DIR%"
    echo.
    echo   convert.bat and %SCRIPT_NAME% must stay in the same folder.
    echo   Download the whole repository folder, do not copy the .bat alone.
    echo.
    pause
    exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo   ERROR: python was not found in PATH.
    echo   Install Python 3.9+ from https://www.python.org/downloads/
    echo   and tick "Add python.exe to PATH" during installation.
    echo.
    pause
    exit /b 1
)

python "%SCRIPT_DIR%%SCRIPT_NAME%" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo   Some files failed to convert. See the messages above.
    pause
)
endlocal & exit /b %RC%
