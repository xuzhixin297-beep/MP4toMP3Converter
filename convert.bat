@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem 把 MP4 文件（可多选）拖到本文件上，即可在同目录生成 MP3。
rem 实际转换由同目录的 mp4_to_mp3.py 完成。

if "%~1"=="" (
    echo.
    echo   用法：把一个或多个 MP4 文件拖到 convert.bat 图标上。
    echo   转换后的 MP3 会保存在 MP4 所在目录。
    echo.
    pause
    exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo   未找到 python 命令。请安装 Python 并勾选 "Add Python to PATH"。
    echo.
    pause
    exit /b 1
)

set "ARGS="
:collect
if "%~1"=="" goto run
set ARGS=%ARGS% "%~1"
shift
goto collect

:run
python "%~dp0mp4_to_mp3.py" %ARGS%
if errorlevel 1 (
    echo.
    echo   转换过程中有文件失败，请查看上方信息。
    pause
)
endlocal
