@echo off
if exist "%~dp0..\saig-hub.cmd" call "%~dp0..\saig-hub.cmd"
chcp 65001 >nul
title SAIG #29 设计稿一键出印刷文件

cd /d "%~dp0"

set PY="%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist %PY% set PY="%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist %PY% set PY=python
set PYTHONUTF8=1

echo.
echo   SAIG #29 设计稿一键出印刷文件
echo   江岸区蜂鸟创意 · B级60分
echo.

if not exist "designs\BOM-A1.png" (
    echo [1/3] 在本机生成几何测试图...
    if exist "demo_fixtures.py" %PY% demo_fixtures.py
)
if not exist "output\BOM-A1_*_印刷稿.pdf" (
    echo [2/3] 批量生成印刷 PDF...
    %PY% engine.py batch
    echo.
) else (
    echo [跳过] 印刷 PDF 已存在
)

echo [3/3] 启动 Web 服务...
echo.
echo   请使用自动打开的工作台，实际地址见下方。
echo   按 Ctrl+C 停止
echo.
%PY% server.py --open
if errorlevel 1 pause