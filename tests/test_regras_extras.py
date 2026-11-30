from random import Random
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.repositorio import Banco
from backend.servico import Erro, Servico
from database.migrate import migrate


class BaralhoTeste(Random):
    def __init__(self, ordem):
        super().__init__(0)
        self.ordem = ordem

    def sample(self, baralho, k):
        return self.ordem[:k]

    def randint(self, a, b):
        return 1


class RegrasExtrasTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        caminho = Path(pasta.name) / "teste.sqlite3"
        migrate(caminho)
        self.banco = Banco(caminho)
        cartas = [("4","copas"),("5","copas"),("6","copas"),("3","paus"),
                  ("2","paus"),("A","paus"),("7","paus")]
        with self.banco.transacao() as repo:
            ordem = [repo.db.execute("SELECT id FROM Carta WHERE valor = ? AND naipe = ?", c).fetchone()[0]
                     for c in cartas]
        self.jogo = Servico(self.banco, BaralhoTeste(ordem))
        ana = self.jogo.criar_sala("Ana", 2)
        codigo = ana["sala"]["codigo"]
        bia = self.jogo.entrar(codigo, "Bia")
        self.tokens = {1: ana["credencial"], 2: bia["credencial"]}
        self.partida = self.jogo.iniciar(codigo, self.tokens[1])["partida_id"]

    def mesa(self, assento):
        return self.jogo.consultar_mesa(self.partida, self.tokens[assento])

    def jogar(self, assento):
        mesa = self.mesa(assento)
        return self.jogo.jogar(self.partida, self.tokens[assento], mesa["versao"], mesa["cartas"][0]["id"])

    def test_seis_na_rodada_seguinte(self):
        pedido = self.jogo.pedir(self.partida, self.tokens[1], 0)
        aceito = self.jogo.responder(self.partida, self.tokens[2], pedido["versao"],
                                    pedido["pedido_pendente"]["id"], "aceitar")
        self.assertEqual(aceito["mao"]["valor_aceito"], 3)
        self.assertIsNone(self.mesa(1)["acoes"]["valor_pedido_disponivel"])
        with self.assertRaises(Erro) as falha:
            self.jogo.pedir(self.partida, self.tokens[1], aceito["versao"])
        self.assertEqual(falha.exception.codigo, "negociacao_encerrada")
        self.jogar(1)
        self.jogar(2)
        mesa = self.mesa(2)
        self.assertEqual(mesa["mao"]["rodadas"][-1]["numero"], 2)
        self.assertEqual(mesa["acoes"]["valor_pedido_disponivel"], 6)
        seis = self.jogo.pedir(self.partida, self.tokens[2], mesa["versao"])
        self.assertEqual(seis["pedido_pendente"]["valor_proposto"], 6)
        fim = self.jogo.responder(self.partida, self.tokens[1], seis["versao"],
                                  seis["pedido_pendente"]["id"], "correr")
        self.assertEqual(fim["placar"][1]["pontos"], 3)

    def test_escura_em_11_a_11(self):
        with self.banco.transacao(escrita=True) as repo:
            repo.db.execute("UPDATE Dupla SET pontos = 11 WHERE partida_id = ?", (self.partida,))
        mesa = self.mesa(1)
        self.assertTrue(mesa["mao_escura"])
        self.assertEqual(mesa["mao"]["valor_aceito"], 1)
        self.assertEqual(mesa["mao"]["vira"]["valor"], "7")
        ids = []
        for assento in (1, 2):
            cartas = self.mesa(assento)["cartas"]
            self.assertEqual(len(cartas), 3)
            self.assertTrue(all(set(carta) == {"id","fechada"} and carta["fechada"] for carta in cartas))
            ids.append({carta["id"] for carta in cartas})
        self.assertTrue(ids[0].isdisjoint(ids[1]))
        self.assertIsNone(mesa["acoes"]["valor_pedido_disponivel"])
        with self.assertRaises(Erro) as falha:
            self.jogo.pedir(self.partida, self.tokens[1], mesa["versao"])
        self.assertEqual(falha.exception.codigo, "sem_truco_na_escura")
        jogada = self.jogar(1)
        self.assertEqual(jogada["mao"]["rodadas"][0]["jogadas"][0]["carta"]["valor"], "4")
        self.jogar(2)
        self.jogar(2)
        final = self.jogar(1)
        self.assertEqual(final["estado"], "encerrada")
        self.assertEqual([dupla["pontos"] for dupla in final["placar"]], [11,12])
