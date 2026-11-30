"""Conexões, transações e consultas ao esquema versionado do projeto."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3


class Banco:
    def __init__(self, caminho: str | Path):
        self.uri = Path(caminho).resolve().as_uri() + "?mode=rw"

    @contextmanager
    def transacao(self, *, escrita=False):
        with closing(sqlite3.connect(self.uri, uri=True, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            fk = db.execute("PRAGMA foreign_keys").fetchone()
            if fk is None or fk[0] != 1:
                raise RuntimeError("Chaves estrangeiras não foram ativadas")
            db.execute("BEGIN IMMEDIATE" if escrita else "BEGIN")
            try:
                yield Repositorio(db)
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def verificar(self):
        try:
            with self.transacao() as repo:
                versoes = {r[0] for r in repo.db.execute("SELECT version FROM schema_migrations")}
                if not {1, 2, 3}.issubset(versoes) or len(repo.baralho()) != 40:
                    raise RuntimeError("Esquema incompleto ou catálogo sem 40 cartas")
        except (sqlite3.Error, RuntimeError) as exc:
            raise RuntimeError("Banco indisponível; confira TRUCO_DB e execute database/migrate.py") from exc


class Repositorio:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def criar_sala(self, codigo, capacidade):
        return self.db.execute("""
            INSERT INTO Sala (codigo, capacidade) VALUES (?, ?) ON CONFLICT (codigo) DO NOTHING RETURNING *
        """, (codigo, capacidade)).fetchone()

    def sala(self, codigo):
        return self.db.execute("""
            SELECT s.*, p.id AS partida_id FROM Sala s
            LEFT JOIN Partida p ON p.sala_id = s.id WHERE s.codigo = ?
        """, (codigo,)).fetchone()

    def criar_jogador(self, sala_id, apelido, assento, anfitriao, hash_acesso):
        return self.db.execute("""
            INSERT INTO Jogador (sala_id, apelido, assento, anfitriao, hash_acesso)
            VALUES (?, ?, ?, ?, ?) RETURNING id, apelido, assento, anfitriao, dupla_id
        """, (sala_id, apelido, assento, anfitriao, hash_acesso)).fetchone()

    def autenticar(self, hash_acesso):
        return self.db.execute("""
            SELECT id, sala_id FROM Jogador WHERE hash_acesso = ?
        """, (hash_acesso,)).fetchone()

    def jogadores(self, sala_id):
        return self.db.execute("""
            SELECT id, apelido, assento, anfitriao, dupla_id FROM Jogador
            WHERE sala_id = ? ORDER BY assento
        """, (sala_id,)).fetchall()

    def criar_partida(self, sala_id):
        self.estado_sala(sala_id, "em_jogo")
        return self.db.execute("INSERT INTO Partida (sala_id) VALUES (?)", (sala_id,)).lastrowid

    def estado_sala(self, sala_id, estado):
        self.db.execute("UPDATE Sala SET estado = ? WHERE id = ?", (estado, sala_id))

    def partida(self, partida_id):
        return self.db.execute("""
            SELECT p.*, s.codigo AS codigo_sala, s.capacidade FROM Partida p JOIN Sala s ON s.id = p.sala_id
            WHERE p.id = ?
        """, (partida_id,)).fetchone()

    def criar_dupla(self, partida_id, numero):
        return self.db.execute("""
            INSERT INTO Dupla (partida_id, numero) VALUES (?, ?)
        """, (partida_id, numero)).lastrowid

    def atribuir_dupla(self, jogador_id, sala_id, dupla_id):
        self.db.execute("UPDATE Jogador SET dupla_id = ? WHERE id = ? AND sala_id = ?", (dupla_id, jogador_id, sala_id))

    def duplas(self, partida_id):
        return self.db.execute("""
            SELECT id, numero, pontos FROM Dupla WHERE partida_id = ? ORDER BY numero
        """, (partida_id,)).fetchall()

    def incrementar_versao(self, partida_id, versao):
        return self.db.execute("""
            UPDATE Partida SET versao = versao + 1 WHERE id = ? AND versao = ? AND estado = 'ativa'
        """, (partida_id, versao)).rowcount == 1

    def passar_turno(self, partida_id, jogador_id):
        self.db.execute("UPDATE Partida SET jogador_turno_id = ? WHERE id = ?", (jogador_id, partida_id))

    def baralho(self):
        return [r[0] for r in self.db.execute("SELECT id FROM Carta ORDER BY id")]

    def mao(self, partida_id, *, anterior=False):
        return self.db.execute("""
            SELECT m.*, c.valor AS vira_valor, c.naipe AS vira_naipe
            FROM Mao m JOIN Carta c ON c.id = m.vira_id WHERE m.partida_id = ?
            ORDER BY m.numero DESC LIMIT 1 OFFSET ?
        """, (partida_id, int(anterior))).fetchone()

    def criar_mao(self, partida_id, numero, vira_id, abertura):
        return self.db.execute("""
            INSERT INTO Mao (partida_id, numero, vira_id, assento_abertura) VALUES (?, ?, ?, ?)
        """, (partida_id, numero, vira_id, abertura)).lastrowid

    def distribuir(self, mao_id, jogador_id, cartas):
        self.db.executemany("""
            INSERT INTO Distribuicao (mao_id, jogador_id, carta_id) VALUES (?, ?, ?)
        """, ((mao_id, jogador_id, carta_id) for carta_id in cartas))

    def cartas_disponiveis(self, mao_id, jogador_id):
        return self.db.execute("""
            SELECT d.id AS distribuicao_id, c.id, c.valor, c.naipe
            FROM Distribuicao d JOIN Carta c ON c.id = d.carta_id
            LEFT JOIN Jogada j ON j.distribuicao_id = d.id
            WHERE d.mao_id = ? AND d.jogador_id = ? AND j.id IS NULL ORDER BY d.id
        """, (mao_id, jogador_id)).fetchall()

    def abrir_rodada(self, mao_id, numero, abertura):
        self.db.execute("INSERT INTO Rodada (mao_id, numero, assento_abertura) VALUES (?, ?, ?)",
                        (mao_id, numero, abertura))

    def rodadas(self, mao_id):
        return self.db.execute("SELECT * FROM Rodada WHERE mao_id = ? ORDER BY numero", (mao_id,)).fetchall()

    def jogadas(self, mao_id, sala_id, partida_id):
        return self.db.execute("""
            SELECT j.rodada_id, j.ordem, g.id AS jogador_id, g.assento, g.dupla_id,
                   c.id AS carta_id, c.valor, c.naipe
            FROM Rodada r JOIN Jogada j ON j.rodada_id = r.id
            JOIN Distribuicao d ON d.id = j.distribuicao_id AND d.mao_id = r.mao_id
            JOIN Jogador g ON g.id = d.jogador_id AND g.sala_id = ?
            JOIN Dupla t ON t.id = g.dupla_id AND t.partida_id = ?
            JOIN Carta c ON c.id = d.carta_id
            WHERE r.mao_id = ? ORDER BY r.numero, j.ordem
        """, (sala_id, partida_id, mao_id)).fetchall()

    def registrar_jogada(self, rodada_id, distribuicao_id, ordem):
        self.db.execute("INSERT INTO Jogada (rodada_id, distribuicao_id, ordem) VALUES (?, ?, ?)",
                        (rodada_id, distribuicao_id, ordem))

    def encerrar_rodada(self, rodada_id, vencedora_id):
        self.db.execute("UPDATE Rodada SET estado = ?, vencedora_id = ? WHERE id = ?",
                        ("empatada" if vencedora_id is None else "vencida", vencedora_id, rodada_id))

    def pedido(self, partida_id, pedido_id):
        return self.db.execute("""
            SELECT p.* FROM Pedido p JOIN Mao m ON m.id = p.mao_id
            WHERE p.id = ? AND m.partida_id = ?
        """, (pedido_id, partida_id)).fetchone()

    def pedido_pendente(self, mao_id):
        return self.db.execute("SELECT * FROM Pedido WHERE mao_id = ? AND estado = 'pendente'", (mao_id,)).fetchone()

    def dupla_que_aceitou(self, mao_id, valor_aceito):
        ultimo = self.db.execute("""
            SELECT desafiada_id, valor_proposto, resposta FROM Pedido
            WHERE mao_id = ? ORDER BY id DESC LIMIT 1
        """, (mao_id,)).fetchone()
        if ultimo is not None and ultimo["valor_proposto"] == valor_aceito and ultimo["resposta"] == "aceitar":
            return ultimo["desafiada_id"]
        return None

    def criar_pedido(self, mao_id, autora, desafiada, anterior, proposto):
        self.db.execute("""
            INSERT INTO Pedido (mao_id, autora_id, desafiada_id, valor_anterior, valor_proposto)
            VALUES (?, ?, ?, ?, ?)
        """, (mao_id, autora, desafiada, anterior, proposto))

    def resolver_pedido(self, pedido_id, jogador_id, resposta):
        return self.db.execute("""
            UPDATE Pedido SET respondente_id = ?, resposta = ?, estado = 'resolvido'
            WHERE id = ? AND estado = 'pendente'
        """, (jogador_id, resposta, pedido_id)).rowcount == 1

    def aceitar_valor(self, mao_id, valor):
        self.db.execute("UPDATE Mao SET valor_aceito = ? WHERE id = ?", (valor, mao_id))

    def encerrar_mao(self, mao_id, vencedora_id):
        return self.db.execute("""
            UPDATE Mao SET estado = ?, vencedora_id = ? WHERE id = ? AND estado = 'ativa'
        """, ("empatada" if vencedora_id is None else "vencida", vencedora_id, mao_id)).rowcount == 1

    def pontuar(self, partida_id, dupla_id, pontos):
        return self.db.execute("""
            UPDATE Dupla SET pontos = pontos + ? WHERE id = ? AND partida_id = ? RETURNING pontos
        """, (pontos, dupla_id, partida_id)).fetchone()[0]

    def encerrar_partida(self, partida_id, sala_id, vencedora_id):
        self.db.execute("""
            UPDATE Partida SET estado = 'encerrada', vencedor_id = ?, jogador_turno_id = NULL WHERE id = ?
        """, (vencedora_id, partida_id))
        self.estado_sala(sala_id, "encerrada")
