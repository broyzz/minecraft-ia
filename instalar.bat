@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Preparando o minecraft-ia...
where uv >nul 2>nul
if errorlevel 1 (
    echo O uv não está instalado. Veja https://docs.astral.sh/uv/ e tente de novo.
    goto fim
)
uv sync --no-dev --inexact
if errorlevel 1 goto erro
".venv\Scripts\python.exe" -m minecraft_ia instalar
if errorlevel 1 goto erro
echo.
echo Pronto! Agora abra o Claude e pergunte: o que faço agora no Minecraft?
goto fim
:erro
echo.
echo A instalação não terminou. Leia a mensagem acima.
:fim
pause
