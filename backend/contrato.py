"""Modelos JSON publicados no OpenAPI."""

from typing import Annotated, Literal
from unicodedata import category

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


MAX_SQLITE_ID = 2**63 - 1
Resposta = Literal["aceitar", "correr", "aumentar"]
CartaId = Annotated[int, Field(strict=True, ge=1, le=MAX_SQLITE_ID)]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Apelido(Entrada):
    apelido: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=24)]

    @field_validator("apelido")
    @classmethod
    def validar_apelido(cls, apelido: str):
        if any(category(letra) == "Cc" for letra in apelido):
            raise ValueError("O apelido não pode conter caracteres de controle")
        return apelido


class CriarSala(Apelido):
    capacidade: Literal[2, 4] = 4


class Acao(Entrada):
    versao: Annotated[int, Field(strict=True, ge=0, le=MAX_SQLITE_ID)]


class NovaJogada(Acao):
    carta_id: CartaId


class NovaResposta(Acao):
    resposta: Resposta


class Jogador(BaseModel):
    assento: int
    apelido: str
    anfitriao: bool
    dupla: int | None


class Sala(BaseModel):
    codigo: str
    capacidade: Literal[2, 4]
    estado: Literal["espera", "em_jogo", "encerrada"]
    partida_id: int | None
    participantes: list[Jogador]
    vagas: int
    eu: Jogador


class Acesso(BaseModel):
    credencial: str
    sala: Sala


class Carta(BaseModel):
    id: int
    valor: str
    naipe: str


class CartaFechada(BaseModel):
    id: int
    fechada: Literal[True]


class Jogada(BaseModel):
    ordem: int
    assento: int
    carta: Carta


class Rodada(BaseModel):
    numero: int
    estado: Literal["aberta", "vencida", "empatada"]
    abertura: int
    vencedora: int | None
    jogadas: list[Jogada]


class Mao(BaseModel):
    numero: int
    estado: Literal["ativa", "vencida", "empatada"]
    abertura: int
    valor_aceito: int
    vencedora: int | None
    vira: Carta
    manilha: str
    rodadas: list[Rodada]


class Pedido(BaseModel):
    id: int
    autora: int
    desafiada: int
    valor_anterior: int
    valor_proposto: int


class Placar(BaseModel):
    dupla: int
    pontos: int


class Acoes(BaseModel):
    jogar: bool
    pedir_truco: bool
    valor_pedido_disponivel: Literal[3, 6, 9, 12] | None
    respostas: list[Resposta]
    proximo_aumento: int | None


class Mesa(BaseModel):
    partida_id: int
    codigo_sala: str
    capacidade: Literal[2, 4]
    estado: Literal["ativa", "encerrada"]
    versao: int
    eu: Jogador
    participantes: list[Jogador]
    turno: int | None
    mao: Mao
    mao_anterior: Mao | None
    cartas: list[Carta | CartaFechada]
    mao_escura: bool
    pedido_pendente: Pedido | None
    placar: list[Placar]
    vencedora: int | None
    acoes: Acoes


class Resultado(BaseModel):
    partida_id: int
    vencedora: int
    placar: list[Placar]
    participantes: list[Jogador]


class DetalheErro(BaseModel):
    codigo: str
    mensagem: str


class Falha(BaseModel):
    erro: DetalheErro
