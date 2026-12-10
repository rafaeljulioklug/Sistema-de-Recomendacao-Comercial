from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from src.backend.app.core.config import configuracoes
from src.backend.app.core.database import get_db
from src.backend.app.api.auth import router as rotas_autenticacao
from src.backend.app.api.cliente import router as rotas_clientes
from src.backend.app.api.upload import router as rotas_importacao
from src.backend.app.api.comercial import router as rotas_comerciais
from src.backend.app.api.relatorios import router as rotas_relatorios
from src.backend.app.api.analises import router as rotas_analises
from src.backend.app.api.regras import router as rotas_regras
from src.backend.app.api.revisao_pedidos import router as rotas_revisao

app = FastAPI(
    title="Sales Intelligence API",
    version="1.1.0",
    description="Indicadores, Cliente 360º e alertas de inteligência comercial",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=configuracoes.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
for router in (
    rotas_autenticacao,
    rotas_clientes,
    rotas_importacao,
    rotas_comerciais,
    rotas_relatorios,
    rotas_analises,
    rotas_regras,
    rotas_revisao,
):
    app.include_router(router, prefix="/api/v1")

PASTA_INTERFACE = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if configuracoes.SERVE_FRONTEND and (PASTA_INTERFACE / "assets").is_dir():
    app.mount(
        "/assets", StaticFiles(directory=PASTA_INTERFACE / "assets"), name="assets"
    )


@app.get("/health", tags=["Healthcheck"], operation_id="health_health_get")
def verificar_api():
    return {"status": "online", "sistema": "Sales Intelligence Backend"}


@app.get("/health/ready", tags=["Healthcheck"], operation_id="ready_health_ready_get")
def verificar_banco(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Banco de dados temporariamente indisponível.")
    return {"status": "online", "banco": "conectado"}


@app.get("/", include_in_schema=False)
def inicio():
    if configuracoes.SERVE_FRONTEND and (PASTA_INTERFACE / "index.html").is_file():
        return FileResponse(PASTA_INTERFACE / "index.html")
    return {
        "status": "online",
        "sistema": "Sales Intelligence Backend",
        "docs": "/docs",
    }


@app.get("/{arquivo}", include_in_schema=False)
def publico(arquivo: str):
    if configuracoes.SERVE_FRONTEND and arquivo in ("favicon.svg", "icons.svg"):
        caminho = PASTA_INTERFACE / arquivo
        if caminho.is_file():
            return FileResponse(caminho)
    raise HTTPException(404, "Recurso não encontrado.")
