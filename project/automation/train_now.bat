@echo off
rem Xadrez IA - executa um treino rapido agora (janela visivel)
cd /d "%~dp0.."
python -m engine.launcher --train --minutes %1
pause
