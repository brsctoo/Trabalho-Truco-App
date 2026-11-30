"""Verificações HTTP reais em processos Uvicorn, com quatro clientes distintos."""

from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, perf_counter, sleep

import httpx

from .apoio import MesaTeste, assentos, falha, sucesso


@contextmanager
def servidor(banco, *, aplicacao="backend.api:app"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
    url = f"http://127.0.0.1:{porta}"
    log = banco.with_suffix(".log")
    raiz = Path(__file__).resolve().parents[1]
    with log.open("w+", encoding="utf-8") as saida, subprocess.Popen(
        [sys.executable, "-m", "uvicorn", aplicacao, "--host", "127.0.0.1",
         "--port", str(porta), "--log-level", "warning"],
        cwd=raiz, env={**os.environ, "TRUCO_DB": str(banco), "PYTHONUTF8": "1"},
        stdout=saida, stderr=subprocess.STDOUT,
    ) as processo, ExitStack() as stack:
        clientes = [stack.enter_context(httpx.Client(base_url=url, timeout=10, trust_env=False)) for _ in range(4)]
        try:
            limite = monotonic() + 15
            while monotonic() < limite and processo.poll() is None:
                try:
                    if clientes[0].get("/openapi.json", timeout=0.5).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(0.05)
            else:
                raise AssertionError(f"Uvicorn não iniciou:\n{log.read_text(encoding='utf-8')}")
            yield clientes
        finally:
            if processo.poll() is None:
                processo.terminate()
                try:
                    processo.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    processo.kill()


def test_partida_completa_e_resultado_apos_reiniciar(banco):
    with servidor(banco) as clientes:
        jogo = MesaTeste(*clientes)
        atual = jogo.completa()
        for _ in range(10):
            atual = sucesso(jogo.pedir(atual["turno"], atual))
            for resposta in ("aumentar", "aumentar", "aumentar", "aceitar"):
                jogador = assentos(atual["pedido_pendente"]["desafiada"])[0]
                atual = sucesso(jogo.responder(jogador, atual, resposta))
            assert atual["mao"]["valor_aceito"] == 12
            numero = atual["mao"]["numero"]
            for _ in range(12):
                turno = atual["turno"]
                antes = jogo.mesa(turno)
                atual = sucesso(jogo.jogar(turno, antes, antes["cartas"][0]["id"]))
                if atual["estado"] == "encerrada" or atual["mao"]["numero"] != numero:
                    break
            if atual["estado"] == "encerrada":
                break
        assert atual["estado"] == "encerrada" and atual["turno"] is None
        assert atual["acoes"] == {"jogar": False, "pedir_truco": False, "respostas": [], "proximo_aumento": None, "valor_pedido_disponivel": None}
        assert atual["cartas"] == []
        assert atual["mao"]["vencedora"] == atual["vencedora"]
        assert atual["placar"] == [{"dupla": d, "pontos": 12 if d == atual["vencedora"] else 0} for d in (1, 2)]
        falha(jogo.jogar(1, atual, 1), 409, "partida_encerrada")
        falha(jogo.pedir(1, atual), 409, "partida_encerrada")
        falha(jogo.responder(1, atual, "correr", 1), 409, "partida_encerrada")
        final = sucesso(jogo.req(4, "GET", f"{jogo.url}/resultado"))
        assert (final["placar"], final["vencedora"]) == (atual["placar"], atual["vencedora"])
        assert sucesso(jogo.req(3, "GET", jogo.sala_url))["estado"] == "encerrada"

    with servidor(banco) as clientes:
        jogo.clientes = clientes
        for assento in range(1, 5):
            assert sucesso(jogo.req(assento, "GET", f"{jogo.url}/resultado")) == final
        assert jogo.mesa(1)["versao"] == atual["versao"]
    print(f"Reinício Uvicorn: {final['placar']}; vencedora: dupla {final['vencedora']}.")


def test_rnf002_cem_acoes_p95(banco):
    duracoes = []
    respondidas = 0
    with servidor(banco) as clientes:
        while len(duracoes) < 100:
            jogo = MesaTeste(*clientes)
            atual = jogo.completa()
            while atual["estado"] != "encerrada" and len(duracoes) < 100:
                if atual["mao"]["valor_aceito"] == 1:
                    atual = sucesso(jogo.pedir(atual["turno"], atual))
                    jogador = assentos(atual["pedido_pendente"]["desafiada"])[0]
                    inicio = perf_counter()
                    resposta = jogo.responder(jogador, atual, "aceitar")
                    respondidas += 1
                else:
                    jogador = atual["turno"]
                    mesa = jogo.mesa(jogador)
                    carta = mesa["cartas"][0]["id"]
                    inicio = perf_counter()
                    resposta = jogo.jogar(jogador, mesa, carta)
                duracoes.append((perf_counter() - inicio) * 1000)
                atual = sucesso(resposta)
    assert 0 < respondidas < 100
    p95 = sorted(duracoes)[94]  # nearest rank para N=100
    print(f"RNF-002: {len(duracoes)} ações ({100 - respondidas} jogadas, {respondidas} respostas), p95={p95:.2f} ms.")
    assert p95 <= 500
