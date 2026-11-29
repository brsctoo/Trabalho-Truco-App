def test_partida_1x1(cliente):
    acesso_a = cliente.post("/salas", json={"apelido": "Ana", "capacidade": 2}).json()
    sala = acesso_a["sala"]
    assert sala["capacidade"] == 2 and sala["vagas"] == 1
    rota = "/salas/" + sala["codigo"]
    auth_a = {"Authorization": "Bearer " + acesso_a["credencial"]}
    assert cliente.post(rota + "/partida", headers=auth_a).status_code == 409
    acesso_b = cliente.post(rota + "/jogadores", json={"apelido": "Bia"}).json()
    assert acesso_b["sala"]["vagas"] == 0
    assert cliente.post(rota + "/jogadores", json={"apelido": "Caio"}).status_code == 409
    auth = {1: auth_a, 2: {"Authorization": "Bearer " + acesso_b["credencial"]}}
    assert cliente.post(rota + "/partida", headers=auth[2]).status_code == 403
    resposta = cliente.post(rota + "/partida", headers=auth_a)
    assert resposta.status_code == 201, resposta.text
    mesa = resposta.json()
    assert mesa["capacidade"] == 2
    assert [(j["assento"], j["dupla"]) for j in mesa["participantes"]] == [(1, 1), (2, 2)]
    partida = "/partidas/" + str(mesa["partida_id"])
    maos = [cliente.get(partida + "/mesa", headers=h).json()["cartas"] for h in auth.values()]
    assert [len(mao) for mao in maos] == [3, 3]
    assert len({c["id"] for mao in maos for c in mao} | {mesa["mao"]["vira"]["id"]}) == 7
    primeiro = mesa["turno"]
    for assento in (primeiro, 3 - primeiro):
        mesa = cliente.get(partida + "/mesa", headers=auth[assento]).json()
        resposta = cliente.post(
            partida + "/jogadas", headers=auth[assento],
            json={"versao": mesa["versao"], "carta_id": mesa["cartas"][0]["id"]},
        )
        assert resposta.status_code == 200, resposta.text
        mesa = resposta.json()
    assert mesa["mao"]["rodadas"][0]["estado"] in {"vencida", "empatada"}
    assert len(mesa["mao"]["rodadas"]) == 2

    # Duas corridas com mão valendo 9 entregam a partida. As aberturas
    # alternam, então admita até três mãos para uma dupla atingir a meta.
    for _ in range(3):
        turno = mesa["turno"]
        mesa = cliente.post(
            partida + "/pedidos", headers=auth[turno], json={"versao": mesa["versao"]},
        ).json()
        for resposta in ("aumentar", "aumentar", "aumentar", "correr"):
            pedido = mesa["pedido_pendente"]
            operacao = cliente.post(
                f'{partida}/pedidos/{pedido["id"]}/respostas',
                headers=auth[pedido["desafiada"]],
                json={"versao": mesa["versao"], "resposta": resposta},
            )
            assert operacao.status_code == 200, operacao.text
            mesa = operacao.json()
        if mesa["estado"] == "encerrada":
            break
    resultado = cliente.get(partida + "/resultado", headers=auth_a).json()
    assert resultado["vencedora"] in {1, 2}
    assert max(d["pontos"] for d in resultado["placar"]) == 18


def test_capacidade_padrao_e_invalida(cliente):
    assert cliente.post("/salas", json={"apelido": "Ana", "capacidade": 3}).status_code == 422
    sala = cliente.post("/salas", json={"apelido": "Ana"}).json()["sala"]
    assert sala["capacidade"] == 4 and sala["vagas"] == 3
