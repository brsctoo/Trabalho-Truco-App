def sucesso(resp, status=200):
    assert resp.status_code == status, resp.text
    return resp.json()


def falha(resp, status, codigo):
    assert resp.status_code == status, resp.text
    assert resp.json()["erro"]["codigo"] == codigo


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


class MesaTeste:
    def __init__(self, *clientes):
        self.clientes = clientes if len(clientes) == 4 else clientes * 4
        primeira = sucesso(self.clientes[0].post("/salas", json={"apelido": "Ana"}), 201)
        self.sala = primeira["sala"]
        self.codigo = self.sala["codigo"]
        self.tokens = [primeira["credencial"]]

    @property
    def sala_url(self):
        return f"/salas/{self.codigo}"

    def entrar(self, apelido):
        entrada = sucesso(self.clientes[len(self.tokens)].post(f"{self.sala_url}/jogadores", json={"apelido": apelido}), 201)
        self.tokens.append(entrada["credencial"])
        return entrada["sala"]

    def req(self, assento, metodo, rota, **kwargs):
        return self.clientes[assento - 1].request(metodo, rota, headers=bearer(self.tokens[assento - 1]), **kwargs)

    def iniciar(self):
        mesa = sucesso(self.req(1, "POST", f"{self.sala_url}/partida"), 201)
        self.url = f"/partidas/{mesa['partida_id']}"
        return mesa

    def completa(self):
        for apelido in ("Bia", "Caio", "Dani"):
            self.entrar(apelido)
        return self.iniciar()

    def mesa(self, assento):
        return sucesso(self.req(assento, "GET", f"{self.url}/mesa"))

    def jogar(self, assento, mesa, carta_id):
        return self.req(assento, "POST", f"{self.url}/jogadas", json={"versao": mesa["versao"], "carta_id": carta_id})

    def pedir(self, assento, mesa):
        return self.req(assento, "POST", f"{self.url}/pedidos", json={"versao": mesa["versao"]})

    def responder(self, assento, mesa, resposta, pedido_id=None):
        pedido_id = pedido_id if pedido_id is not None else mesa["pedido_pendente"]["id"]
        return self.req(assento, "POST", f"{self.url}/pedidos/{pedido_id}/respostas",
                        json={"versao": mesa["versao"], "resposta": resposta})


def assentos(dupla):
    return (1, 3) if dupla == 1 else (2, 4)
