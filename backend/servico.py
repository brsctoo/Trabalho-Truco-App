"""Casos de uso: autenticação, regras do motor e persistência atômica."""

from hashlib import sha256
import re
import secrets

from . import motor
from .repositorio import Banco


class Erro(Exception):
    def __init__(self, status: int, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.status = status
        self.codigo = codigo


def hash_credencial(credencial):
    return sha256(credencial.encode("ascii")).hexdigest()


def jogador_publico(jogador, numeros):
    return {
        "assento": jogador["assento"], "apelido": jogador["apelido"],
        "anfitriao": bool(jogador["anfitriao"]), "dupla": numeros.get(jogador["dupla_id"]),
    }


class Servico:
    def __init__(self, banco: Banco, rng=None):
        self.banco = banco
        self.rng = rng if rng is not None else secrets.SystemRandom()

    @staticmethod
    def _identidade(repo, token):
        jogador = repo.autenticar(hash_credencial(token)) if re.fullmatch(r"[\w-]{43}", token, re.ASCII) else None
        if jogador is None:
            raise Erro(401, "credencial_invalida", "Credencial ausente ou inválida.")
        return jogador

    @staticmethod
    def _sala(repo, codigo):
        sala = repo.sala(codigo.upper())
        if sala is None:
            raise Erro(404, "sala_nao_encontrada", "Sala não encontrada.")
        return sala

    @staticmethod
    def _participante(identidade, sala_id, jogadores):
        if identidade["sala_id"] != sala_id:
            raise Erro(403, "fora_da_sala", "A credencial não pertence a esta sala ou partida.")
        return next(j for j in jogadores if j["id"] == identidade["id"])

    @staticmethod
    def _jogador_novo(repo, sala_id, apelido, assento):
        token = secrets.token_urlsafe(32)
        jogador = repo.criar_jogador(sala_id, apelido, assento, assento == 1, hash_credencial(token))
        return jogador, token

    @staticmethod
    def _sala_publica(sala, jogadores, eu, duplas):
        numeros = {d["id"]: d["numero"] for d in duplas}
        return {
            "codigo": sala["codigo"], "estado": sala["estado"], "partida_id": sala["partida_id"],
            "participantes": [jogador_publico(j, numeros) for j in jogadores],
            "capacidade": sala["capacidade"],
            "vagas": sala["capacidade"] - len(jogadores) if sala["estado"] == "espera" else 0,
            "eu": jogador_publico(eu, numeros),
        }

    def criar_sala(self, apelido, capacidade=4):
        with self.banco.transacao(escrita=True) as repo:
            for _ in range(10):
                sala = repo.criar_sala(secrets.token_hex(4).upper(), capacidade)
                if sala is not None:
                    break
            else:
                raise Erro(503, "codigo_indisponivel", "Não foi possível gerar um código de sala.")
            jogador, token = self._jogador_novo(repo, sala["id"], apelido, 1)
            return {"credencial": token, "sala": self._sala_publica({**sala, "partida_id": None}, [jogador], jogador, [])}

    def entrar(self, codigo, apelido):
        with self.banco.transacao(escrita=True) as repo:
            sala = self._sala(repo, codigo)
            if sala["estado"] != "espera":
                raise Erro(409, "sala_ja_iniciada", "A sala já iniciou a partida.")
            jogadores = repo.jogadores(sala["id"])
            ocupados = {j["assento"] for j in jogadores}
            assento = next((n for n in range(1, sala["capacidade"] + 1) if n not in ocupados), None)
            if assento is None:
                raise Erro(409, "sala_cheia", "A sala está cheia.")
            if any(j["apelido"] == apelido for j in jogadores):
                raise Erro(409, "apelido_duplicado", "O apelido já está em uso nesta sala.")
            jogador, token = self._jogador_novo(repo, sala["id"], apelido, assento)
            jogadores = sorted([*jogadores, jogador], key=lambda j: j["assento"])
            return {"credencial": token, "sala": self._sala_publica(sala, jogadores, jogador, [])}

    def consultar_sala(self, codigo, token):
        with self.banco.transacao() as repo:
            identidade = self._identidade(repo, token)
            sala = self._sala(repo, codigo)
            jogadores = repo.jogadores(sala["id"])
            eu = self._participante(identidade, sala["id"], jogadores)
            return self._sala_publica(sala, jogadores, eu, repo.duplas(sala["partida_id"]))

    def iniciar(self, codigo, token):
        with self.banco.transacao(escrita=True) as repo:
            identidade = self._identidade(repo, token)
            sala = self._sala(repo, codigo)
            jogadores = repo.jogadores(sala["id"])
            eu = self._participante(identidade, sala["id"], jogadores)
            if not eu["anfitriao"] or eu["assento"] != 1:
                raise Erro(403, "somente_anfitriao", "Só o anfitrião pode iniciar a partida.")
            if sala["estado"] != "espera":
                raise Erro(409, "sala_ja_iniciada", "A sala já iniciou a partida.")
            if len(jogadores) != sala["capacidade"]:
                raise Erro(409, "sala_incompleta", f'São necessários {sala["capacidade"]} jogadores.')
            partida_id = repo.criar_partida(sala["id"])
            duplas = {n: repo.criar_dupla(partida_id, n) for n in (1, 2)}
            for j in jogadores:
                repo.atribuir_dupla(j["id"], sala["id"], duplas[motor.numero_dupla(j["assento"])])
            self._abrir_mao(repo, partida_id, jogadores)
            return self._mesa(repo, partida_id, eu["id"])

    def _abrir_mao(self, repo, partida_id, jogadores, anterior=None):
        abertura, vira_id, cartas = motor.distribuir(
            repo.baralho(), anterior["assento_abertura"] if anterior is not None else None, self.rng, len(jogadores),
        )
        numero = 1 if anterior is None else anterior["numero"] + 1
        mao_id = repo.criar_mao(partida_id, numero, vira_id, abertura)
        for j in jogadores:
            repo.distribuir(mao_id, j["id"], cartas[j["assento"]])
        repo.abrir_rodada(mao_id, 1, abertura)
        repo.passar_turno(partida_id, next(j["id"] for j in jogadores if j["assento"] == abertura))

    def _partida(self, repo, partida_id, token):
        identidade = self._identidade(repo, token)
        partida = repo.partida(partida_id)
        if partida is None:
            raise Erro(404, "partida_nao_encontrada", "Partida não encontrada.")
        jogadores = repo.jogadores(partida["sala_id"])
        eu = self._participante(identidade, partida["sala_id"], jogadores)
        return partida, jogadores, eu

    def consultar_mesa(self, partida_id, token):
        with self.banco.transacao() as repo:
            _, _, eu = self._partida(repo, partida_id, token)
            return self._mesa(repo, partida_id, eu["id"])

    def consultar_resultado(self, partida_id, token):
        with self.banco.transacao() as repo:
            partida, jogadores, _ = self._partida(repo, partida_id, token)
            if partida["estado"] != "encerrada":
                raise Erro(409, "resultado_indisponivel", "A partida ainda está em andamento.")
            duplas = repo.duplas(partida_id)
            numeros = {d["id"]: d["numero"] for d in duplas}
            return {
                "partida_id": partida_id, "vencedora": numeros[partida["vencedor_id"]],
                "placar": self._placar(duplas), "participantes": [jogador_publico(j, numeros) for j in jogadores],
            }

    @staticmethod
    def _placar(duplas):
        return [{"dupla": d["numero"], "pontos": d["pontos"]} for d in duplas]

    @staticmethod
    def _mao_publica(repo, mao, partida, numeros):
        if mao is None:
            return None
        rodadas = {
            r["id"]: {
                "numero": r["numero"], "estado": r["estado"], "abertura": r["assento_abertura"],
                "vencedora": numeros.get(r["vencedora_id"]), "jogadas": [],
            } for r in repo.rodadas(mao["id"])
        }
        for j in repo.jogadas(mao["id"], partida["sala_id"], partida["id"]):
            rodadas[j["rodada_id"]]["jogadas"].append({
                "ordem": j["ordem"], "assento": j["assento"],
                "carta": {"id": j["carta_id"], "valor": j["valor"], "naipe": j["naipe"]},
            })
        return {
            "numero": mao["numero"], "estado": mao["estado"], "abertura": mao["assento_abertura"],
            "valor_aceito": mao["valor_aceito"], "vencedora": numeros.get(mao["vencedora_id"]),
            "vira": {"id": mao["vira_id"], "valor": mao["vira_valor"], "naipe": mao["vira_naipe"]},
            "manilha": motor.manilha(mao["vira_valor"]), "rodadas": list(rodadas.values()),
        }

    @staticmethod
    def _mao_escura(duplas):
        return len(duplas) == 2 and all(d["pontos"] == 11 for d in duplas)

    @staticmethod
    def _valor_para_pedir(repo, mao, dupla_id):
        valor = mao["valor_aceito"]
        if valor == 1:
            return 3
        proximo = motor.AUMENTOS.get(valor)
        if proximo is not None and repo.dupla_que_aceitou(mao["id"], valor) == dupla_id:
            return proximo
        return None

    def _mesa(self, repo, partida_id, jogador_id):
        partida = repo.partida(partida_id)
        jogadores = {j["id"]: j for j in repo.jogadores(partida["sala_id"])}
        eu = jogadores[jogador_id]
        duplas = repo.duplas(partida_id)
        numeros = {d["id"]: d["numero"] for d in duplas}
        mao = repo.mao(partida_id)
        ativa = partida["estado"] == "ativa" and mao["estado"] == "ativa"
        escura = ativa and self._mao_escura(duplas)
        cartas = repo.cartas_disponiveis(mao["id"], jogador_id) if ativa else []
        pedido = repo.pedido_pendente(mao["id"]) if ativa else None
        respostas, aumento = [], None
        if pedido is not None and eu["dupla_id"] == pedido["desafiada_id"]:
            aumento = motor.AUMENTOS.get(pedido["valor_proposto"])
            respostas = ["aceitar", "correr"] + (["aumentar"] if aumento is not None else [])
        turno = jogadores.get(partida["jogador_turno_id"])
        pode_jogar = ativa and pedido is None and bool(cartas) and partida["jogador_turno_id"] == jogador_id
        valor_pedido = self._valor_para_pedir(repo, mao, eu["dupla_id"]) if pode_jogar and not escura else None
        return {
            "partida_id": partida_id, "codigo_sala": partida["codigo_sala"], "capacidade": partida["capacidade"],
            "estado": partida["estado"], "versao": partida["versao"],
            "eu": jogador_publico(eu, numeros),
            "participantes": [jogador_publico(j, numeros) for j in jogadores.values()],
            "turno": turno["assento"] if turno is not None else None,
            "mao": self._mao_publica(repo, mao, partida, numeros),
            "mao_anterior": self._mao_publica(repo, repo.mao(partida_id, anterior=True), partida, numeros),
            "cartas": (
                [{"id": c["distribuicao_id"], "fechada": True} for c in cartas]
                if escura else [{k: c[k] for k in ("id", "valor", "naipe")} for c in cartas]
            ),
            "mao_escura": escura,
            "pedido_pendente": None if pedido is None else {
                "id": pedido["id"], "autora": numeros[pedido["autora_id"]],
                "desafiada": numeros[pedido["desafiada_id"]],
                "valor_anterior": pedido["valor_anterior"], "valor_proposto": pedido["valor_proposto"],
            },
            "placar": self._placar(duplas), "vencedora": numeros.get(partida["vencedor_id"]),
            "acoes": {
                "jogar": pode_jogar, "pedir_truco": valor_pedido == 3,
                "valor_pedido_disponivel": valor_pedido,
                "respostas": respostas, "proximo_aumento": aumento,
            },
        }

    def _acao(self, partida_id, token, versao, aplicar, *args):
        with self.banco.transacao(escrita=True) as repo:
            partida, jogadores, eu = self._partida(repo, partida_id, token)
            if partida["estado"] != "ativa":
                raise Erro(409, "partida_encerrada", "A partida já terminou.")
            if not repo.incrementar_versao(partida_id, versao):
                raise Erro(409, "versao_desatualizada", "Atualize a mesa antes de agir.")
            mao = repo.mao(partida_id)
            if mao["estado"] != "ativa":
                raise Erro(409, "mao_encerrada", "A mão já terminou.")
            duplas = {d["id"] for d in repo.duplas(partida_id)}
            if eu["dupla_id"] not in duplas:
                raise Erro(403, "fora_da_sala", "O jogador não integra uma dupla desta partida.")
            aplicar(repo, partida, mao, jogadores, eu, duplas, *args)
            return self._mesa(repo, partida_id, eu["id"])

    @staticmethod
    def _exigir_turno(repo, partida, mao, eu):
        if repo.pedido_pendente(mao["id"]) is not None:
            raise Erro(409, "pedido_pendente", "O jogo está pausado aguardando a resposta ao pedido.")
        if partida["jogador_turno_id"] != eu["id"]:
            raise Erro(409, "fora_do_turno", "Não é a sua vez.")

    def jogar(self, partida_id, token, versao, carta_id):
        return self._acao(partida_id, token, versao, self._jogar, carta_id)

    def _jogar(self, repo, partida, mao, jogadores, eu, duplas, carta_id):
        self._exigir_turno(repo, partida, mao, eu)
        cartas = repo.cartas_disponiveis(mao["id"], eu["id"])
        identificador = "distribuicao_id" if self._mao_escura(repo.duplas(partida["id"])) else "id"
        carta = next((c for c in cartas if c[identificador] == carta_id), None)
        if carta is None:
            raise Erro(409, "carta_indisponivel", "A carta não está disponível na sua mão.")

        rodadas = repo.rodadas(mao["id"])
        rodada = rodadas[-1]
        jogadas = [j for j in repo.jogadas(mao["id"], partida["sala_id"], partida["id"])
                   if j["rodada_id"] == rodada["id"]]
        capacidade = partida["capacidade"]
        if rodada["estado"] != "aberta" or len(jogadas) >= capacidade or any(j["jogador_id"] == eu["id"] for j in jogadas):
            raise Erro(409, "rodada_indisponivel", "A rodada não aceita outra carta desse jogador.")
        repo.registrar_jogada(rodada["id"], carta["distribuicao_id"], len(jogadas) + 1)

        if len(jogadas) + 1 == capacidade:
            lances = [motor.Lance(j["assento"], j["dupla_id"], j["valor"], j["naipe"]) for j in jogadas]
            lances.append(motor.Lance(eu["assento"], eu["dupla_id"], carta["valor"], carta["naipe"]))
            vencedora, abertura = motor.resolver_rodada(lances, mao["vira_valor"], rodada["assento_abertura"], capacidade)
            repo.encerrar_rodada(rodada["id"], vencedora)
            resultados = [r["vencedora_id"] for r in rodadas[:-1]] + [vencedora]
            encerrou, vencedora_mao = motor.resolver_mao(resultados)
            if encerrou:
                self._encerrar_mao(repo, partida, mao, jogadores, duplas, vencedora_mao)
                return
            repo.abrir_rodada(mao["id"], rodada["numero"] + 1, abertura)
        else:
            abertura = motor.proximo_assento(eu["assento"], capacidade)
        repo.passar_turno(partida["id"], next(j["id"] for j in jogadores if j["assento"] == abertura))

    def pedir(self, partida_id, token, versao):
        return self._acao(partida_id, token, versao, self._pedir)

    def _pedir(self, repo, partida, mao, jogadores, eu, duplas):
        self._exigir_turno(repo, partida, mao, eu)
        if self._mao_escura(repo.duplas(partida["id"])):
            raise Erro(409, "sem_truco_na_escura", "Não pode aumentar o valor da mão em 11 a 11.")
        proximo = self._valor_para_pedir(repo, mao, eu["dupla_id"])
        if proximo is None:
            raise Erro(409, "negociacao_encerrada", "Sua dupla não pode fazer outro pedido nesta mão.")
        outra = next(iter(duplas - {eu["dupla_id"]}))
        repo.criar_pedido(mao["id"], eu["dupla_id"], outra, mao["valor_aceito"], proximo)

    def responder(self, partida_id, token, versao, pedido_id, resposta):
        return self._acao(partida_id, token, versao, self._responder, pedido_id, resposta)

    def _responder(self, repo, partida, mao, jogadores, eu, duplas, pedido_id, resposta):
        pedido = repo.pedido(partida["id"], pedido_id)
        if pedido is None:
            raise Erro(404, "pedido_nao_encontrado", "Pedido não encontrado nesta partida.")
        if pedido["mao_id"] != mao["id"] or pedido["estado"] != "pendente":
            raise Erro(409, "pedido_resolvido", "O pedido não está mais pendente.")
        if eu["dupla_id"] != pedido["desafiada_id"]:
            raise Erro(403, "dupla_nao_desafiada", "Só a dupla desafiada pode responder.")
        if pedido["autora_id"] not in duplas or pedido["valor_anterior"] != mao["valor_aceito"]:
            raise Erro(409, "pedido_inconsistente", "O pedido não corresponde ao estado da mão.")
        proposto = pedido["valor_proposto"]
        proximo = motor.AUMENTOS.get(proposto)
        if resposta == "aumentar" and proximo is None:
            raise Erro(409, "limite_da_proposta", "Em Doze, só é possível aceitar ou correr.")
        if not repo.resolver_pedido(pedido_id, eu["id"], resposta):
            raise Erro(409, "pedido_resolvido", "O pedido não está mais pendente.")
        if resposta == "correr":
            self._encerrar_mao(repo, partida, mao, jogadores, duplas, pedido["autora_id"])
        else:
            repo.aceitar_valor(mao["id"], proposto)
            if resposta == "aumentar":
                repo.criar_pedido(mao["id"], pedido["desafiada_id"], pedido["autora_id"], proposto, proximo)

    def _encerrar_mao(self, repo, partida, mao, jogadores, duplas, vencedora):
        if vencedora is not None and vencedora not in duplas:
            raise Erro(409, "dupla_invalida", "A dupla vencedora não pertence à partida.")
        if not repo.encerrar_mao(mao["id"], vencedora):
            raise Erro(409, "mao_encerrada", "A mão já terminou.")
        if vencedora is not None and repo.pontuar(partida["id"], vencedora, mao["valor_aceito"]) >= 12:
            repo.encerrar_partida(partida["id"], partida["sala_id"], vencedora)
        else:
            self._abrir_mao(repo, partida["id"], jogadores, mao)
