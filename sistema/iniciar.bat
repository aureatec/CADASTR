@echo off
cd /d "%~dp0"
echo Instalando o que falta (so na primeira vez demora)...
python -m pip install -q -r requirements.txt
echo.
echo Sistema rodando. Abra no navegador: http://localhost:8000
echo Para parar, feche esta janela.
echo.
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
