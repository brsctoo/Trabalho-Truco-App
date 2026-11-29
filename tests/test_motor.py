from random import Random

import pytest

from backend import motor


def test_distribuicao_e_abertura():
    baralho = list(range(1, 41))
    rng = Random(11)
    abertura, vira, maos = motor.distribuir(baralho, None, rng)
    assert 1 <= abertura <= 4
    assert set(maos) == {1, 2, 3, 4} and all(len(cartas) == 3 for cartas in maos.values())
    assert len({vira, *(c for cartas in maos.values() for c in cartas)}) == 13
    assert motor.distribuir(baralho, 4, rng)[0] == 1


def test_forca_comum_e_manilhas():
    fraca_para_forte = ("4", "5", "6", "7", "Q", "J", "K", "A", "2", "3")
    for anterior, seguinte in zip(fraca_para_forte, fraca_para_forte[1:] + ("4",)):
        assert motor.manilha(anterior) == seguinte
        comuns = [{motor.forca(v, n, anterior) for n in motor.NAIPES} for v in fraca_para_forte if v != seguinte]
        manilhas = [motor.forca(seguinte, n, anterior) for n in ("ouros", "espadas", "copas", "paus")]
        assert all(len(f) == 1 for f in comuns)
        ordenadas = [next(iter(f)) for f in comuns] + manilhas
        assert ordenadas == sorted(set(ordenadas))


def test_abertura_da_rodada_por_vitoria_ou_empate():
    lances = [motor.Lance(1, 10, "3", "copas"), motor.Lance(2, 20, "2", "paus"),
              motor.Lance(3, 10, "3", "espadas"), motor.Lance(4, 20, "A", "paus")]
    assert motor.resolver_rodada(lances, "J", 1) == (10, 1)  # Mesmo valor na mesma dupla.
    lances[1] = motor.Lance(2, 20, "3", "ouros")
    assert motor.resolver_rodada(lances, "J", 1) == (None, 1)  # Naipe comum não desempata.
    lances[-1] = motor.Lance(4, 20, "K", "ouros")
    assert motor.resolver_rodada(lances, "J", 1) == (20, 4)  # Manilha fraca supera o 3.


@pytest.mark.parametrize(("resultados", "esperado"), [
    ([1], (False, None)), ([None], (False, None)),
    ([1, 1], (True, 1)), ([None, 2], (True, 2)), ([1, None], (True, 1)),
    ([1, 2], (False, None)), ([1, 2, None], (True, 1)), ([2, 1, 1], (True, 1)),
    ([None, None], (False, None)), ([None, None, 2], (True, 2)), ([None, None, None], (True, None)),
])
def test_resolucao_rn005(resultados, esperado):
    assert motor.resolver_mao(resultados) == esperado
