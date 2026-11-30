"""Servidor de teste que entrega a interface e a API na mesma origem."""
from pathlib import Path

from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.api import criar_app


FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
app = criar_app()


@app.get("/", include_in_schema=False)
def pagina_inicial():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    html = html.replace('content="http://127.0.0.1:8000"', 'content=""', 1)
    return HTMLResponse(html)


app.mount("/", StaticFiles(directory=FRONTEND), name="frontend")
