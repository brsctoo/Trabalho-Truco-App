"""Regras puras do Truco Paulista, sem HTTP ou SQLite."""

from dataclasses import dataclass
from random import Random


VALORES = ("4", "5", "6", "7", "Q", "J", "K", "A", "2", "3")
NAIPES = ("ouros", "espadas", "copas", "paus")
AUMENTOS = {3: 6, 6: 9, 9: 12}


def proximo_assento(assento: int, capacidade: int = 4) -> int:
    return assento % capacidade + 1


def numero_dupla(assento: int) -> int:
    return 2 - assento % 2


def distribuir(baralho: list[int], abertura_anterior: int | None, rng: Random, capacidade: int = 4):
    cartas = rng.sample(baralho, 3 * capacidade + 1)
    abertura = rng.randint(1, capacidade) if abertura_anterior is None else proximo_assento(abertura_anterior, capacidade)
    maos = {assento: cartas[3 * (assento - 1):3 * assento] for assento in range(1, capacidade + 1)}
    return abertura, cartas[-1], maos


def manilha(vira: str) -> str:
    return VALORES[(VALORES.index(vira) + 1) % len(VALORES)]


def forca(valor: str, naipe: str, vira: str) -> int:
    return len(VALORES) + NAIPES.index(naipe) if valor == manilha(vira) else VALORES.index(valor)


@dataclass(frozen=True)
class Lance:
    assento: int
    dupla_id: int
    valor: str
    naipe: str


def resolver_rodada(lances: list[Lance], vira: str, abertura: int, capacidade: int = 4) -> tuple[int | None, int]:
    """Retorna a dupla vencedora e o próximo assento de abertura."""
    if len(lances) != capacidade or {l.assento for l in lances} != set(range(1, capacidade + 1)):
        raise ValueError("Uma rodada completa exige uma jogada por assento")
    forcas = [forca(l.valor, l.naipe, vira) for l in lances]
    maior = max(forcas)
    melhores = [l for l, f in zip(lances, forcas) if f == maior]
    primeira = melhores[0]  # Lances em ordem: em empate dentro da dupla, vale quem jogou primeiro.
    if any(l.dupla_id != primeira.dupla_id for l in melhores):
        return None, abertura
    return primeira.dupla_id, primeira.assento


def resolver_mao(rodadas: list[int | None]) -> tuple[bool, int | None]:
    """Recebe apenas rodadas resolvidas, na ordem; None representa empate."""
    if len(rodadas) < 2:
        return False, None
    primeira, segunda = rodadas[:2]
    if primeira == segunda and primeira is not None:
        return True, primeira
    if (primeira is None) != (segunda is None):
        return True, primeira if primeira is not None else segunda
    if len(rodadas) == 3:
        terceira = rodadas[2]
        return True, terceira if terceira is not None else primeira
    return False, None
