"""Rotas REST da mesa privada, servidas por Uvicorn."""

from contextlib import asynccontextmanager
import os
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import contrato
from .repositorio import Banco
from .servico import Erro, Servico


def credencial(bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]):
    if bearer is None:
        raise Erro(401, "credencial_invalida", "Credencial ausente ou inválida.")
    return bearer.credentials


def servico(request: Request):
    return request.app.state.servico


Token = Annotated[str, Depends(credencial)]
Jogo = Annotated[Servico, Depends(servico)]
Id = Annotated[int, Path(ge=1, le=contrato.MAX_SQLITE_ID)]
router = APIRouter(responses={503: {"model": contrato.Falha, "description": "Servidor ocupado"}})
entrada = {409: {"model": contrato.Falha}, 422: {"model": contrato.Falha}}
protegida = {**entrada, **{status: {"model": contrato.Falha} for status in (401, 403, 404)}}


@router.post("/salas", status_code=201, response_model=contrato.Acesso, responses={422: entrada[422]})
def criar_sala(dados: contrato.CriarSala, jogo: Jogo):
    return jogo.criar_sala(dados.apelido, dados.capacidade)


@router.post("/salas/{codigo}/jogadores", status_code=201, response_model=contrato.Acesso,
             responses={**entrada, 404: protegida[404]})
def entrar(codigo: str, dados: contrato.Apelido, jogo: Jogo):
    return jogo.entrar(codigo, dados.apelido)


@router.get("/salas/{codigo}", response_model=contrato.Sala, responses=protegida)
def consultar_sala(codigo: str, token: Token, jogo: Jogo):
    return jogo.consultar_sala(codigo, token)


@router.post("/salas/{codigo}/partida", status_code=201, response_model=contrato.Mesa, responses=protegida)
def iniciar(codigo: str, token: Token, jogo: Jogo):
    return jogo.iniciar(codigo, token)


@router.post("/partidas/{id}/jogadas", response_model=contrato.Mesa, responses=protegida)
def jogar(id: Id, dados: contrato.NovaJogada, token: Token, jogo: Jogo):
    return jogo.jogar(id, token, dados.versao, dados.carta_id)


@router.post("/partidas/{id}/pedidos", response_model=contrato.Mesa, responses=protegida)
def pedir(id: Id, dados: contrato.Acao, token: Token, jogo: Jogo):
    return jogo.pedir(id, token, dados.versao)


@router.post("/partidas/{id}/pedidos/{pedidoId}/respostas", response_model=contrato.Mesa, responses=protegida)
def responder(id: Id, pedidoId: Id, dados: contrato.NovaResposta, token: Token, jogo: Jogo):
    return jogo.responder(id, token, dados.versao, pedidoId, dados.resposta)


@router.get("/partidas/{id}/mesa", response_model=contrato.Mesa, responses=protegida)
def mesa(id: Id, token: Token, jogo: Jogo):
    return jogo.consultar_mesa(id, token)


@router.get("/partidas/{id}/resultado", response_model=contrato.Resultado, responses=protegida)
def resultado(id: Id, token: Token, jogo: Jogo):
    return jogo.consultar_resultado(id, token)


def falha(status, codigo, mensagem):
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"erro": {"codigo": codigo, "mensagem": mensagem}}, status_code=status, headers=headers)


def criar_app(caminho_banco=None, origens=None, rng=None):
    banco = Banco(caminho_banco if caminho_banco is not None else os.getenv("TRUCO_DB", "truco.sqlite3"))
    if origens is None:
        configuracao = os.getenv("TRUCO_ORIGENS", "http://localhost:5173,http://127.0.0.1:5173")
        origens = [origem.strip() for origem in configuracao.split(",") if origem.strip()]

    @asynccontextmanager
    async def lifespan(_app):
        banco.verificar()
        yield

    app = FastAPI(title="Truco Paulista", version="1.0.0", lifespan=lifespan)
    app.state.servico = Servico(banco, rng)
    app.include_router(router)

    @app.middleware("http")
    async def impedir_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Erro)
    async def erro_jogo(_request, exc):
        return falha(exc.status, exc.codigo, str(exc))

    @app.exception_handler(RequestValidationError)
    async def erro_validacao(_request, _exc):
        return falha(422, "dados_invalidos", "Campos da requisição ausentes ou inválidos.")

    @app.exception_handler(sqlite3.OperationalError)
    async def erro_operacional(_request, exc):
        codigo = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if codigo in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return falha(503, "banco_ocupado", "Servidor ocupado. Consulte a mesa antes de repetir.")
        raise exc

    app.add_middleware(CORSMiddleware, allow_origins=origens, allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type"])
    return app


app = criar_app()
