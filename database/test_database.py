"""Verificações de integração em arquivos SQLite descartáveis."""

from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from migrate import migrate


CLI = Path(__file__).with_name("migrate.py")
TABLES = {
    "Sala", "Jogador", "Partida", "Dupla", "Carta", "Mao", "Distribuicao", "Rodada", "Jogada", "Pedido"
}


def run_cli(path):
    result = subprocess.run([sys.executable, "-X", "utf8", str(CLI), str(path)], capture_output=True, encoding="utf-8")
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout


def connect(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys = ON")
    return db


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "truco.sqlite3"

    def test_catalogo_e_reexecucao(self):
        self.assertFalse(self.path.exists())
        self.assertIn("002_catalogo_cartas.sql", run_cli(self.path))
        with closing(connect(self.path)) as db:
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertEqual(tables, TABLES | {"schema_migrations"})
            catalog = db.execute("SELECT valor, naipe FROM Carta").fetchall()
            self.assertEqual(len(catalog), 40)
            self.assertEqual(set(catalog), {(v, n) for v in "4567QJKA23" for n in ("paus", "copas", "espadas", "ouros")})
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertIn("Nenhuma migração pendente.", run_cli(self.path))
            self.assertEqual(db.execute("SELECT count(*) FROM Carta").fetchone(), (40,))
            self.assertEqual(db.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall(), [(1,), (2,), (3,)])

    def test_restricoes_historico_e_resultado(self):
        run_cli(self.path)
        with closing(connect(self.path)) as db, db:
            db.executescript("""
                INSERT INTO Sala (id, codigo) VALUES (1, 'ABC'), (2, 'DEF');
                INSERT INTO Jogador (id, sala_id, apelido, assento, anfitriao, hash_acesso)
                VALUES (1, 1, 'Ana', 1, 1, 'hash-teste'), (2, 1, 'Bia', 2, 0, 'hash-teste'),
                       (3, 1, 'Caio', 3, 0, 'hash-teste'), (4, 1, 'Dani', 4, 0, 'hash-teste'),
                       (5, 2, 'Ana', 1, 1, 'hash-teste');
                INSERT INTO Partida (id, sala_id, jogador_turno_id) VALUES (1, 1, 1);
                INSERT INTO Dupla (id, partida_id, numero) VALUES (1, 1, 1), (2, 1, 2);
                UPDATE Jogador SET dupla_id = 2 - (assento % 2) WHERE sala_id = 1;
                UPDATE Sala SET estado = 'em_jogo' WHERE id = 1;
                INSERT INTO Mao (id, partida_id, vira_id, numero, assento_abertura) VALUES (1, 1, 40, 1, 1);
                INSERT INTO Distribuicao (mao_id, jogador_id, carta_id)
                SELECT 1, ((id - 1) % 4) + 1, id FROM Carta WHERE id BETWEEN 1 AND 12 ORDER BY id;
                INSERT INTO Rodada (id, mao_id, numero, assento_abertura) VALUES (1, 1, 1, 1);
                INSERT INTO Jogada (rodada_id, distribuicao_id, ordem) VALUES (1, 1, 1);
                UPDATE Partida SET jogador_turno_id = 2 WHERE id = 1;
                INSERT INTO Pedido (id, mao_id, autora_id, desafiada_id, valor_anterior, valor_proposto)
                VALUES (1, 1, 2, 1, 1, 3);
            """)
            rejected = [
                ("FK inválida", "INSERT INTO Partida (sala_id) VALUES (999)", "FOREIGN KEY constraint failed"),
                ("assento duplicado", "INSERT INTO Jogador (sala_id, apelido, assento, hash_acesso) VALUES (1, 'Eva', 1, 'h')", "Jogador.sala_id, Jogador.assento"),
                ("apelido duplicado", "INSERT INTO Jogador (sala_id, apelido, assento, hash_acesso) VALUES (2, 'Ana', 2, 'h')", "Jogador.sala_id, Jogador.apelido"),
                ("segunda partida", "INSERT INTO Partida (sala_id) VALUES (1)", "Partida.sala_id"),
                ("carta repetida", "INSERT INTO Distribuicao (mao_id, jogador_id, carta_id) VALUES (1, 2, 1)", "Distribuicao.mao_id, Distribuicao.carta_id"),
                ("distribuição reutilizada", "INSERT INTO Jogada (rodada_id, distribuicao_id, ordem) VALUES (1, 1, 2)", "Jogada.distribuicao_id"),
                ("ordem repetida", "INSERT INTO Jogada (rodada_id, distribuicao_id, ordem) VALUES (1, 2, 1)", "Jogada.rodada_id, Jogada.ordem"),
                ("segundo pedido pendente", "INSERT INTO Pedido (mao_id, autora_id, desafiada_id, valor_anterior, valor_proposto) VALUES (1, 1, 2, 3, 6)", "Pedido.mao_id"),
            ]
            for label, sql, error in rejected:
                with self.subTest(label=label):
                    with self.assertRaises(sqlite3.IntegrityError) as caught:
                        db.execute(sql)
                    self.assertIn(error, str(caught.exception))

            db.execute("UPDATE Pedido SET estado = 'resolvido', resposta = 'aumentar', respondente_id = 1 WHERE id = 1")
            db.execute("UPDATE Mao SET valor_aceito = 3 WHERE id = 1")
            db.execute("""
                INSERT INTO Pedido (id, mao_id, autora_id, desafiada_id, valor_anterior, valor_proposto)
                VALUES (2, 1, 1, 2, 3, 6)
            """)
            self.assertEqual(db.execute("""
                SELECT m.valor_aceito, p.valor_anterior, p.valor_proposto, p.autora_id
                FROM Pedido p JOIN Mao m ON m.id = p.mao_id WHERE p.estado = 'pendente'
            """).fetchall(), [(3, 3, 6, 1)])
            self.assertEqual(db.execute("SELECT estado, resposta FROM Pedido WHERE id = 1").fetchone(), ("resolvido", "aumentar"))

            # Simula 10 pontos acumulados em mãos anteriores, depois a corrida ao Seis.
            db.execute("UPDATE Dupla SET pontos = 10 WHERE id = 1")
            db.execute("UPDATE Pedido SET estado = 'resolvido', resposta = 'correr', respondente_id = 2 WHERE id = 2")
            db.execute("UPDATE Mao SET estado = 'vencida', vencedora_id = 1 WHERE id = 1")
            db.execute("UPDATE Dupla SET pontos = pontos + (SELECT valor_aceito FROM Mao WHERE id = 1) WHERE id = 1")
            db.execute("UPDATE Partida SET estado = 'encerrada', vencedor_id = 1, jogador_turno_id = NULL WHERE id = 1")
            db.execute("UPDATE Sala SET estado = 'encerrada' WHERE id = 1")

        with closing(connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT estado, vencedor_id FROM Partida").fetchone(), ("encerrada", 1))
            self.assertEqual(db.execute("SELECT numero, pontos FROM Dupla ORDER BY numero").fetchall(), [(1, 13), (2, 0)])
            self.assertEqual(db.execute("SELECT estado, resposta FROM Pedido ORDER BY id").fetchall(), [
                ("resolvido", "aumentar"), ("resolvido", "correr")
            ])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_falha_reverte_ddl_dados_e_versao(self):
        for bad_sql in ("INSERT INTO Base VALUES (1);", "COMMIT;"):
            with self.subTest(sql=bad_sql), TemporaryDirectory() as tmp:
                directory = Path(tmp)
                path = directory / "rollback.sqlite3"
                (directory / "001_base.sql").write_text("CREATE TABLE Base (id INTEGER PRIMARY KEY);", encoding="utf-8")
                (directory / "002_falha.sql").write_text(
                    "CREATE TABLE Parcial (id INTEGER PRIMARY KEY); INSERT INTO Base VALUES (1); " + bad_sql,
                    encoding="utf-8",
                )
                with redirect_stdout(StringIO()), self.assertRaisesRegex(RuntimeError, "002_falha.sql"):
                    migrate(path, directory)
                with closing(connect(path)) as db:
                    self.assertEqual(db.execute("SELECT version FROM schema_migrations").fetchall(), [(1,)])
                    self.assertEqual(db.execute("SELECT * FROM Base").fetchall(), [])
                    self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name = 'Parcial'").fetchone())


if __name__ == "__main__":
    unittest.main()
