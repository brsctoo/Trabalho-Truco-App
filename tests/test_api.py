from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from random import Random
import sqlite3
from threading import Barrier

from fastapi.testclient import TestClient
import pytest

from backend.api import criar_app
from .apoio import MesaTeste, assentos, bearer, falha, sucesso


def ids(cartas):
    return {c["id"] for c in cartas}


def assert_privacidade(respostas, total_ocultas, todas_cartas):
    assert len(respostas) == 4
    for i, mesa in enumerate(respostas, 1):
        assert mesa["eu"]["assento"] == i
        assert ids(mesa["cartas"]) == todas_cartas[i]
        outras = set().union(*(v for a, v in todas_cartas.items() if a != i))
        assert len(outras) == total_ocultas - len(todas_cartas[i])
        publicas = {mesa["mao"]["vira"]["id"]} | {
            j["carta"]["id"] for rodada in mesa["mao"]["rodadas"] for j in rodada["jogadas"]
        }
        assert not publicas & outras
        assert all("cartas" not in p for p in mesa["participantes"])


def test_sala_validacao_autorizacao_e_privacidade(cliente, banco):
    falha(cliente.post("/salas", json={"apelido": "   "}), 422, "dados_invalidos")
    falha(cliente.post("/salas", json={"apelido": "A\tB"}), 422, "dados_invalidos")
    falha(cliente.post("/salas/INEXISTENTE/jogadores", json={"apelido": "Eva"}), 404, "sala_nao_encontrada")
    jogo = MesaTeste(cliente)
    assert jogo.sala["estado"] == "espera" and jogo.sala["vagas"] == 3 and jogo.sala["partida_id"] is None
    sem_acesso = cliente.get(jogo.sala_url)
    falha(sem_acesso, 401, "credencial_invalida")
    assert sem_acesso.headers["WWW-Authenticate"] == "Bearer"
    falha(cliente.get(jogo.sala_url, headers=bearer("a" * 43)), 401, "credencial_invalida")
    falha(jogo.req(1, "POST", f"{jogo.sala_url}/partida"), 409, "sala_incompleta")
    falha(cliente.post(f"{jogo.sala_url}/jogadores", json={"apelido": " Ana "}), 409, "apelido_duplicado")
    assert [jogo.entrar(n)["eu"]["assento"] for n in ("Bia", "Caio", "Dani")] == [2, 3, 4]
    falha(cliente.post(f"{jogo.sala_url}/jogadores", json={"apelido": "Eva"}), 409, "sala_cheia")
    falha(jogo.req(2, "POST", f"{jogo.sala_url}/partida"), 403, "somente_anfitriao")

    inicial = jogo.iniciar()
    assert inicial == jogo.mesa(1)
    assert [p["dupla"] for p in inicial["participantes"]] == [1, 2, 1, 2]
    assert inicial["versao"] == 0 and inicial["mao"]["valor_aceito"] == 1
    sala = sucesso(jogo.req(3, "GET", jogo.sala_url))
    assert (sala["partida_id"], sala["estado"], sala["vagas"]) == (inicial["partida_id"], "em_jogo", 0)
    falha(jogo.req(1, "POST", f"{jogo.sala_url}/partida"), 409, "sala_ja_iniciada")
    falha(cliente.post(f"{jogo.sala_url}/jogadores", json={"apelido": "Eva"}), 409, "sala_ja_iniciada")
    falha(jogo.req(3, "GET", f"{jogo.url}/resultado"), 409, "resultado_indisponivel")

    outro = MesaTeste(cliente)
    outra_mesa = outro.completa()
    assert outra_mesa["partida_id"] != inicial["partida_id"]
    falha(outro.req(1, "GET", jogo.sala_url), 403, "fora_da_sala")
    for sufixo in ("mesa", "resultado"):
        falha(outro.req(3, "GET", f"{jogo.url}/{sufixo}"), 403, "fora_da_sala")
    falha(outro.req(1, "POST", f"{jogo.url}/pedidos", json={"versao": 0}), 403, "fora_da_sala")

    visoes = [jogo.mesa(a) for a in range(1, 5)]
    with closing(sqlite3.connect(banco)) as db:
        dados = db.execute("""
            SELECT g.assento, d.carta_id FROM Distribuicao d JOIN Jogador g ON g.id = d.jogador_id
            JOIN Mao m ON m.id = d.mao_id WHERE m.partida_id = ?
        """, (inicial["partida_id"],)).fetchall()
        hashes = {r[0] for r in db.execute("SELECT hash_acesso FROM Jogador")}
    assert len(set(jogo.tokens + outro.tokens)) == 8
    assert hashes == {sha256(t.encode()).hexdigest() for t in jogo.tokens + outro.tokens}
    assert len(dados) == 12 and len({c for _, c in dados}) == 12
    maos = {a: {c for assento, c in dados if a == assento} for a in range(1, 5)}
    assert set(map(len, maos.values())) == {3}
    assert_privacidade(visoes, 12, maos)
    assert all("credencial" not in v and "hash_acesso" not in str(v) for v in visoes)
    turno = inicial["turno"]
    carta = next(iter(maos[turno]))
    sucesso(jogo.jogar(turno, inicial, carta))
    maos[turno].remove(carta)
    assert_privacidade([jogo.mesa(a) for a in range(1, 5)], 11, maos)


def test_jogadas_invalidas_pausa_e_aceite(cliente):
    jogo = MesaTeste(cliente)
    inicial = jogo.completa()
    abre = inicial["turno"]
    outro = abre % 4 + 1
    atual = jogo.mesa(abre)
    carta = atual["cartas"][0]["id"]
    carta_alheia = jogo.mesa(outro)["cartas"][0]["id"]
    falha(jogo.pedir(outro, atual), 409, "fora_do_turno")
    falha(jogo.jogar(outro, atual, carta_alheia), 409, "fora_do_turno")
    falha(jogo.jogar(abre, atual, carta_alheia), 409, "carta_indisponivel")
    assert jogo.mesa(abre) == atual

    pendente = sucesso(jogo.pedir(abre, atual))
    p = pendente["pedido_pendente"]
    assert (p["valor_proposto"], pendente["mao"]["valor_aceito"], pendente["turno"]) == (3, 1, abre)
    assert not pendente["acoes"]["jogar"] and pendente["acoes"]["respostas"] == []
    falha(jogo.jogar(abre, pendente, carta), 409, "pedido_pendente")
    falha(jogo.pedir(abre, pendente), 409, "pedido_pendente")
    falha(jogo.responder(abre, pendente, "correr"), 403, "dupla_nao_desafiada")
    assert jogo.mesa(outro)["acoes"]["proximo_aumento"] == 6
    aceito = sucesso(jogo.responder(outro, pendente, "aceitar"))
    assert aceito["turno"] == abre and aceito["mao"]["valor_aceito"] == 3 and aceito["pedido_pendente"] is None
    assert aceito == jogo.mesa(outro)
    falha(jogo.pedir(abre, aceito), 409, "negociacao_encerrada")
    falha(jogo.responder(outro, aceito, "aceitar", p["id"]), 409, "pedido_resolvido")

    jogou = sucesso(jogo.jogar(abre, aceito, carta))
    assert jogou == jogo.mesa(abre)
    assert jogou["turno"] == outro and carta not in ids(jogou["cartas"])
    assert jogou["mao"]["rodadas"][0]["jogadas"][0]["carta"]["id"] == carta
    falha(jogo.jogar(abre, jogou, carta), 409, "fora_do_turno")
    falha(jogo.jogar(abre, aceito, carta), 409, "versao_desatualizada")


def test_escala_ate_doze_e_pedido_de_outra_partida(cliente):
    jogo = MesaTeste(cliente)
    atual = jogo.completa()
    atual = sucesso(jogo.pedir(atual["turno"], atual))
    estranho = MesaTeste(cliente)
    me = estranho.completa()
    me = sucesso(estranho.pedir(me["turno"], me))
    falha(jogo.responder(1, atual, "aceitar", me["pedido_pendente"]["id"]), 404, "pedido_nao_encontrado")

    inicio = atual["turno"]
    for anterior, proximo in [(3, 6), (6, 9), (9, 12)]:
        pedido = atual["pedido_pendente"]
        jogador = assentos(pedido["desafiada"])[1]  # Também pode responder o parceiro.
        assert jogo.mesa(jogador)["acoes"]["proximo_aumento"] == proximo
        atual = sucesso(jogo.responder(jogador, atual, "aumentar"))
        novo = atual["pedido_pendente"]
        assert (novo["autora"], novo["desafiada"]) == (pedido["desafiada"], pedido["autora"])
        assert (atual["mao"]["valor_aceito"], novo["valor_anterior"], novo["valor_proposto"]) == (anterior, anterior, proximo)
        assert atual["turno"] == inicio
        falha(jogo.responder(jogador, atual, "aumentar", pedido["id"]), 409, "pedido_resolvido")

    ultimo = atual["pedido_pendente"]
    respondente = assentos(ultimo["desafiada"])[0]
    antes = jogo.mesa(respondente)
    assert antes["acoes"]["respostas"] == ["aceitar", "correr"] and antes["acoes"]["proximo_aumento"] is None
    falha(jogo.responder(respondente, antes, "aumentar"), 409, "limite_da_proposta")
    assert jogo.mesa(respondente) == antes
    depois = sucesso(jogo.responder(respondente, antes, "aceitar"))
    assert depois["mao"]["valor_aceito"] == 12 and depois["turno"] == inicio and depois["pedido_pendente"] is None


def concorrentes(*funcoes):
    barreira = Barrier(len(funcoes), timeout=10)

    def chamada(f):
        barreira.wait()
        return f()

    with ThreadPoolExecutor(max_workers=len(funcoes)) as pool:
        return [f.result(timeout=15) for f in [pool.submit(chamada, call) for call in funcoes]]


def test_concorrencia_jogadas_e_corrida_de_seis(cliente, banco):
    jogo = MesaTeste(cliente)
    atual = jogo.completa()
    vez = atual["turno"]
    minha = jogo.mesa(vez)
    c1, c2, _ = [c["id"] for c in minha["cartas"]]
    respostas = concorrentes(lambda: jogo.jogar(vez, minha, c1), lambda: jogo.jogar(vez, minha, c2))
    assert sorted(r.status_code for r in respostas) == [200, 409]
    atual = jogo.mesa(1)
    assert atual["versao"] == 1 and len(atual["mao"]["rodadas"][0]["jogadas"]) == 1

    atual = sucesso(jogo.pedir(atual["turno"], atual))
    atual = sucesso(jogo.responder(assentos(atual["pedido_pendente"]["desafiada"])[0], atual, "aumentar"))
    assert atual["mao"]["valor_aceito"] == 3 and atual["pedido_pendente"]["valor_proposto"] == 6
    seis = atual["pedido_pendente"]
    d1, d2 = assentos(seis["desafiada"])
    respostas = concorrentes(lambda: jogo.responder(d1, atual, "correr"), lambda: jogo.responder(d2, atual, "correr"))
    assert sorted(r.status_code for r in respostas) == [200, 409]
    nova = jogo.mesa(1)
    assert nova["versao"] == atual["versao"] + 1
    assert {p["dupla"]: p["pontos"] for p in nova["placar"]} == {seis["autora"]: 3, seis["desafiada"]: 0}
    assert nova["mao"]["numero"] == 2 and nova["mao"]["valor_aceito"] == 1
    assert nova["mao"]["abertura"] == atual["mao"]["abertura"] % 4 + 1
    assert nova["mao_anterior"]["vencedora"] == seis["autora"]
    falha(jogo.responder(d1, nova, "correr", seis["id"]), 409, "pedido_resolvido")
    with closing(sqlite3.connect(banco)) as db:
        assert db.execute("SELECT estado, resposta FROM Pedido ORDER BY id").fetchall() == [
            ("resolvido", "aumentar"), ("resolvido", "correr"),
        ]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


class BaralhoFixo(Random):
    def __init__(self, cartas):
        super().__init__(0)
        self.cartas = cartas

    def sample(self, baralho, k):
        return self.cartas if self.cartas is not None else super().sample(baralho, k)

    def randint(self, a, b):
        return 1


@pytest.mark.parametrize(("rodadas", "vencedora"), [
    ((1, 1), 1), ((None, 2), 2), ((1, None), 1), ((2, 1, None), 2),
    ((1, 2, 2), 2), ((None, None, 2), 2), ((None, None, None), None),
])
def test_resolucao_e_proxima_mao_pela_api(banco, rodadas, vencedora):
    with closing(sqlite3.connect(banco)) as db:
        baralho = {(v, n): id for id, v, n in db.execute("SELECT id, valor, naipe FROM Carta")}
    naipes = ("paus", "copas", "espadas", "ouros")
    maos = {a: [] for a in range(1, 5)}
    for r, (alto, baixo) in enumerate(zip(("3", "2", "A"), ("4", "5", "6"))):
        resultado = rodadas[r] if r < len(rodadas) else None
        altos = {1: {3}, 2: {4}, None: {1, 2}}[resultado]
        for a in maos:
            maos[a].append(baralho[(alto if a in altos else baixo, naipes[a - 1])])
    fixo = BaralhoFixo([c for cartas in maos.values() for c in cartas] + [baralho[("J", "paus")]])
    with TestClient(criar_app(banco, rng=fixo)) as cliente:
        jogo = MesaTeste(cliente)
        atual = jogo.completa()
        abertura = 1
        for i, resultado in enumerate(rodadas):
            assento = abertura
            for ordem in range(1, 5):
                assert atual["turno"] == assento
                atual = sucesso(jogo.jogar(assento, atual, maos[assento][i]))
                assento = assento % 4 + 1
                if ordem == 4 and i + 1 < len(rodadas):
                    retrato = jogo.mesa(atual["turno"])
                    falha(jogo.jogar(atual["turno"], retrato, maos[atual["turno"]][i]), 409, "carta_indisponivel")
                    assert jogo.mesa(atual["turno"]) == retrato
            r = (atual["mao_anterior"] or atual["mao"])["rodadas"][i]
            assert r["vencedora"] == resultado and r["abertura"] == abertura
            assert [j["assento"] for j in r["jogadas"]] == [(abertura - 1 + n) % 4 + 1 for n in range(4)]
            if resultado:
                abertura = resultado + 2
        assert atual["mao_anterior"]["estado"] == ("empatada" if vencedora is None else "vencida")
        assert atual["mao_anterior"]["vencedora"] == vencedora
        assert atual["mao"]["numero"] == 2
        assert atual["turno"] == atual["mao"]["abertura"] == 2
        assert atual["placar"] == [{"dupla": d, "pontos": int(d == vencedora)} for d in (1, 2)]


def test_cors_e_corpo_invalido(cliente):
    requisicao = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    local = cliente.options("/salas", headers={**requisicao, "Origin": "http://localhost:5173"})
    assert local.status_code == 200 and local.headers["access-control-allow-origin"] == "http://localhost:5173"
    remoto = cliente.options("/salas", headers={**requisicao, "Origin": "https://outro.example"})
    assert remoto.status_code == 400 and "access-control-allow-origin" not in remoto.headers
    jogo = MesaTeste(cliente)
    jogo.completa()
    falha(jogo.req(1, "POST", f"{jogo.url}/jogadas", json={"carta_id": 1}), 422, "dados_invalidos")
    falha(jogo.req(1, "POST", f"{jogo.url}/jogadas", json={"versao": True, "carta_id": 1}), 422, "dados_invalidos")
    assert jogo.req(1, "GET", f"{jogo.url}/mesa").headers["cache-control"] == "no-store"


def test_falha_ao_distribuir_reverte_corrida_e_pontuacao(banco):
    class FalhaNaSegundaMao(Random):
        falhar = False

        def sample(self, baralho, k):
            if self.falhar:
                raise RuntimeError("Falha simulada na distribuição")
            return super().sample(baralho, k)

    rng = FalhaNaSegundaMao(3)
    with TestClient(criar_app(banco, rng=rng), raise_server_exceptions=False) as cliente:
        jogo = MesaTeste(cliente)
        atual = jogo.completa()
        pendente = sucesso(jogo.pedir(atual["turno"], atual))
        d = assentos(pendente["pedido_pendente"]["desafiada"])[0]
        antes = jogo.mesa(d)
        rng.falhar = True
        assert jogo.responder(d, antes, "correr").status_code == 500
        assert jogo.mesa(d) == antes
        rng.falhar = False
        depois = sucesso(jogo.responder(d, antes, "correr"))
        assert depois["versao"] == antes["versao"] + 1 and depois["mao"]["numero"] == 2
        assert sum(p["pontos"] for p in depois["placar"]) == 1
