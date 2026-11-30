# Backend — Truco Paulista

## Executar no PowerShell

Na raiz do repositório, com Python 3.11+ (SQLite 3.35+). Não é preciso ativar o ambiente virtual no PowerShell:

```powershell
py -3 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-dev.txt
& $python database/migrate.py .\truco.sqlite3
if ($LASTEXITCODE -ne 0) { throw 'Falha na migracao' }
$env:TRUCO_DB = Join-Path (Get-Location) 'truco.sqlite3'
$env:TRUCO_ORIGENS = 'http://localhost:5173,http://127.0.0.1:5173'
& $python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

- API: `http://127.0.0.1:8000`. Swagger: [`/docs`](http://127.0.0.1:8000/docs). Esquema: [`/openapi.json`](http://127.0.0.1:8000/openapi.json).
- `TRUCO_DB` indica o arquivo persistente; o padrão é `truco.sqlite3` no diretório de execução. O servidor exige o banco já migrado e não cria nem reinicia uma partida ao subir.
- `TRUCO_ORIGENS` é a lista de origens CORS separadas por vírgula, sem caminhos nem barra final. As duas origens do exemplo são o padrão; ajuste à URL exata do frontend. Não se usam cookies. Fora do ambiente local, sirva a API por HTTPS para proteger as credenciais.
- Para instalar só o necessário para subir o servidor, use `requirements.txt` em vez de `requirements-dev.txt`.

Para validar em outro terminal, também na raiz:

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python database/test_database.py -v
if ($LASTEXITCODE -ne 0) { throw 'Falha nos testes do banco' }
& $python -m pytest -q -s tests
if ($LASTEXITCODE -ne 0) { throw 'Falha nos testes do backend' }
```

Não é preciso manter o servidor manual ligado para testar: a suíte aplica as migrações em arquivos temporários e abre instâncias de Uvicorn em portas locais livres para as verificações de reinício e latência. Ela não usa o arquivo em `TRUCO_DB`.

## Credencial e rotas

O **código da sala** é o convite, não uma credencial. Criação e ingresso devolvem `{ "credencial": "...", "sala": { ... } }`. Guarde a credencial do jogador e envie `Authorization: Bearer <credencial>` nas demais rotas. Não compartilhe esse valor nem o inclua em URLs ou logs. O servidor emite um token aleatório por assento e persiste somente seu hash SHA-256. Não há endpoint para recuperar um token perdido.

| Método e caminho | Corpo JSON | Sucesso |
| --- | --- | --- |
| `POST /salas` | `{"apelido":"Ana","capacidade":2}` | `201` · acesso e sala |
| `POST /salas/{codigo}/jogadores` | `{"apelido":"Bia"}` | `201` · acesso e sala |
| `GET /salas/{codigo}` | — | `200` · sala |
| `POST /salas/{codigo}/partida` | — | `201` · mesa na visão do anfitrião |
| `POST /partidas/{id}/jogadas` | `{"versao":3,"carta_id":20}` | `200` · mesa atualizada |
| `POST /partidas/{id}/pedidos` | `{"versao":0}` | `200` · mesa com pedido inicial de Truco |
| `POST /partidas/{id}/pedidos/{pedidoId}/respostas` | `{"versao":2,"resposta":"aceitar"}` | `200` · mesa atualizada |
| `GET /partidas/{id}/mesa` | — | `200` · mesa na visão do solicitante |
| `GET /partidas/{id}/resultado` | — | `200` · resultado persistido |

`capacidade` em `POST /salas` aceita 2 ou 4. O padrão é 4. No modo de dois jogadores, os assentos 1 e 2 ficam em lados opostos, cada jogador recebe três cartas, a rodada fecha com duas jogadas e a vitória continua em 12 ou mais. Os objetos de sala e mesa informam `capacidade`. A migração 003 preserva as salas existentes com capacidade 4.

`apelido`: 1 a 24 caracteres após remover espaços nas pontas, sem caracteres de controle. A comparação de duplicidade é exata e distingue maiúsculas. `resposta`: `aceitar`, `correr` ou `aumentar`. Use `Content-Type: application/json` nos POSTs com corpo. Os campos das ações são obrigatórios; não envie assento ou dupla como identidade.

### Sala de espera e primeiros pedidos HTTP

```powershell
$api = 'http://127.0.0.1:8000'
$ana = Invoke-RestMethod -Method Post -Uri "$api/salas" -ContentType 'application/json' -Body '{"apelido":"Ana"}'
$codigo = $ana.sala.codigo
$auth = @{ Authorization = "Bearer $($ana.credencial)" }
$bia = Invoke-RestMethod -Method Post -Uri "$api/salas/$codigo/jogadores" -ContentType 'application/json' -Body '{"apelido":"Bia"}'
$sala = Invoke-RestMethod -Uri "$api/salas/$codigo" -Headers $auth
```

Exemplo de `GET /salas/D70A3F29` com a credencial da Ana:

```json
{
  "codigo": "D70A3F29",
  "estado": "espera",
  "partida_id": null,
  "participantes": [
    {"assento": 1, "apelido": "Ana", "anfitriao": true, "dupla": null},
    {"assento": 2, "apelido": "Bia", "anfitriao": false, "dupla": null}
  ],
  "vagas": 2,
  "eu": {"assento": 1, "apelido": "Ana", "anfitriao": true, "dupla": null}
}
```

Mostre «Iniciar» se `estado === "espera" && vagas === 0 && eu.anfitriao`. Os demais jogadores podem consultar essa rota até `partida_id` deixar de ser `null`; o estado passa a `em_jogo` e depois a `encerrada`. O jogo usa consultas periódicas da mesa, sem WebSocket. Após obter o ID da partida, por exemplo:

```powershell
# Depois de quatro jogadores entrarem, somente a credencial da Ana pode iniciar.
$mesa = Invoke-RestMethod -Method Post -Uri "$api/salas/$codigo/partida" -Headers $auth
$id = $mesa.partida_id
$mesa = Invoke-RestMethod -Uri "$api/partidas/$id/mesa" -Headers $auth
if ($mesa.acoes.jogar) {
    $jogada = @{ versao = $mesa.versao; carta_id = $mesa.cartas[0].id } | ConvertTo-Json -Compress
    $mesa = Invoke-RestMethod -Method Post -Uri "$api/partidas/$id/jogadas" -Headers $auth -ContentType 'application/json' -Body $jogada
}
```

### Mesa e botões

Exemplo: Ana abriu Truco e a dupla 2 respondeu com Seis. É o turno suspenso do assento 1; agora qualquer jogador da dupla 1 pode responder.

```json
{
  "partida_id": 1,
  "codigo_sala": "D70A3F29",
  "estado": "ativa",
  "versao": 2,
  "eu": {"assento": 1, "apelido": "Ana", "anfitriao": true, "dupla": 1},
  "participantes": [
    {"assento": 1, "apelido": "Ana", "anfitriao": true, "dupla": 1},
    {"assento": 2, "apelido": "Bia", "anfitriao": false, "dupla": 2},
    {"assento": 3, "apelido": "Caio", "anfitriao": false, "dupla": 1},
    {"assento": 4, "apelido": "Dani", "anfitriao": false, "dupla": 2}
  ],
  "turno": 1,
  "mao": {
    "numero": 1, "estado": "ativa", "abertura": 1, "valor_aceito": 3, "vencedora": null,
    "vira": {"id": 39, "valor": "3", "naipe": "espadas"}, "manilha": "4",
    "rodadas": [{"numero": 1, "estado": "aberta", "abertura": 1, "vencedora": null, "jogadas": []}]
  },
  "mao_anterior": null,
  "cartas": [
    {"id": 2, "valor": "4", "naipe": "copas"},
    {"id": 20, "valor": "Q", "naipe": "ouros"},
    {"id": 33, "valor": "2", "naipe": "paus"}
  ],
  "pedido_pendente": {"id": 2, "autora": 2, "desafiada": 1, "valor_anterior": 3, "valor_proposto": 6},
  "placar": [{"dupla": 1, "pontos": 0}, {"dupla": 2, "pontos": 0}],
  "vencedora": null,
  "acoes": {"jogar": false, "pedir_truco": false, "respostas": ["aceitar", "correr", "aumentar"], "proximo_aumento": 9}
}
```

- **Turno e valor em disputa:** use `turno` (número do assento) para indicar quem joga ou retoma a vez. Se `pedido_pendente` não for `null`, a mesa está pausada. Mostre `mao.valor_aceito` separado de `pedido_pendente.valor_proposto` e indique `pedido_pendente.desafiada` como a dupla que responde.
- **Cartas:** habilite seleção de `cartas[].id` se `acoes.jogar` for `true`. `cartas` contém somente as cartas ainda disponíveis do solicitante, inclusive durante a pausa; fica vazia ao encerrar a partida. Vira, manilha e `rodadas[].jogadas` (ordem, assento, carta) são públicas. A API nunca mostra a distribuição alheia.
- **Negociação:** mostre Truco quando `acoes.pedir_truco` for `true`. Mostre apenas os botões presentes em `acoes.respostas`; use `acoes.proximo_aumento` no rótulo de «Aumentar». Em Doze, `proximo_aumento` é `null` e a dupla desafiada tem só Aceitar e Correr. Use o `id` do pedido pendente, que muda em cada contraproposta.
- **Transições:** `mao` é a mão mais recente; `mao_anterior` preserva o retrato público da mão encerrada anterior, inclusive a última jogada. Em caso de corrida, a rodada interrompida pode continuar com estado `aberta` no histórico, mas a mão está `vencida` e não aceita novas jogadas. `vencedora`, `dupla`, `autora` e `desafiada` representam **números** das duplas (`1` ou `2`), não IDs de banco.
- **Versão:** envie a `versao` da mesa que gerou a ação. Ela começa em `0` e avança uma vez por ação aceita, inclusive quando a ação abre outra mão. Se chegar `409 versao_desatualizada`, consulte a mesa novamente e não repita a ação automaticamente. Ao receber respostas de consultas em ordem diferente, não substitua a mesa por uma versão menor.
- **Resultado:** quando `estado` for `encerrada`, `turno` é `null` e não há ações de jogo. `GET /partidas/{id}/resultado` devolve `partida_id`, `vencedora`, `placar` e `participantes` no mesmo formato da mesa. Exemplo de placar: `[{"dupla":1,"pontos":13},{"dupla":2,"pontos":6}]` com `vencedora: 1`. Só participantes podem consultar.

### Aumentos após o aceite e mão na escura

Use `acoes.valor_pedido_disponivel` para apresentar o pedido inicial ou um aumento
no turno (3, 6, 9 ou 12). Envie a mesma requisição a `POST /partidas/{id}/pedidos`.
Depois de um aceite, a dupla que aceitou tem direito ao próximo aumento, mesmo numa
rodada posterior da mesma mão. As contrapropostas a um pedido pendente continuam
usando `acoes.proximo_aumento` e a rota de respostas.

Com o placar em 11 a 11, `mao_escura` é true. A mão vale um ponto, a vira e as
jogadas feitas são públicas, e nenhum jogador pode pedir Truco ou aumento. A mão
privada contém objetos fechados como `{"id":25,"fechada":true}`. Mostre o verso e
envie esse `id` no campo `carta_id`. Ele identifica a distribuição naquele modo,
sem revelar o valor ou naipe. Em mãos abertas, o formato da carta permanece o mesmo.
Em caso de empate em 11 a 11, o placar fica igual e a próxima mão segue na escura.

### Erros esperados

```json
{"erro":{"codigo":"versao_desatualizada","mensagem":"Atualize a mesa antes de agir."}}
```

| HTTP | Códigos (use `erro.codigo` no frontend) |
| --- | --- |
| `401` | `credencial_invalida` (ausente ou inválida; `WWW-Authenticate: Bearer`) |
| `403` | `fora_da_sala`, `somente_anfitriao`, `dupla_nao_desafiada` |
| `404` | `sala_nao_encontrada`, `partida_nao_encontrada`, `pedido_nao_encontrado` |
| `409` | `sala_ja_iniciada`, `sala_cheia`, `sala_incompleta`, `apelido_duplicado`, `partida_encerrada`, `resultado_indisponivel`, `versao_desatualizada`, `fora_do_turno`, `carta_indisponivel`, `rodada_indisponivel`, `mao_encerrada`, `negociacao_encerrada`, `pedido_pendente`, `pedido_resolvido`, `limite_da_proposta`, `pedido_inconsistente`, `dupla_invalida` |
| `422` | `dados_invalidos` (JSON inválido, campos inválidos/ausentes, ou ID inválido) |
| `503` | `banco_ocupado`, `codigo_indisponivel`; consulte a mesa antes de uma nova tentativa |

## Implementação e escopo

`api.py` trata HTTP, `contrato.py` define os modelos JSON, `motor.py` resolve regras sem HTTP nem SQLite, `servico.py` executa os casos de uso e `repositorio.py` concentra SQLite. A API abre uma conexão por operação, ativa as FKs e usa `BEGIN IMMEDIATE` nas escritas. Identidade, escopo da partida, versão, turno, carta e estado do pedido são validados antes do commit. A resposta ao pedido e o encerramento/pontuação da mão usam atualizações condicionadas ao estado; falhas revertem também a versão.

Se as cartas mais fortes empatarem **dentro da mesma dupla**, vence a dupla e abre a próxima rodada quem jogou primeiro entre essas cartas. Empate entre duplas mantém a abertura da rodada anterior. Mão de onze, mão de ferro e carta coberta estão fora desta versão.

Referências: [UC, RF, RN, RNF e diagramas de sequência publicados](https://github.com/brsctoo/Trabalho-Truco/tree/d9397de/docs), e [guia do banco](../database/README.md). A verificação RNF-005 de teclado/tamanhos de tela pertence à interface, não a esta entrega.

## Resultados observados

Executado em Linux x86_64, com Python 3.14.7, SQLite 3.53.1, FastAPI 0.165.0 e Uvicorn 0.55.0. Os comandos PowerShell são as instruções de reprodução; a execução abaixo foi em Linux.

- **3 testes do banco** (`python database/test_database.py -v`) e **29 testes do backend** (`python -m pytest -q -s tests`) passaram. A suíte verificou a sala e o início, a privacidade com quatro credenciais, o bloqueio cruzado entre partidas, a força das cartas e os empates, o turno, a negociação até Doze e as recusas sem alteração, inclusive rollback de uma corrida quando a distribuição seguinte falha.
- Duas jogadas simultâneas para a mesma versão produziram uma jogada válida; duas respostas concorrentes ao mesmo Seis produziram uma corrida válida, **3 pontos** para a autora e uma única mão nova.
- A partida de teste encerrou com a **dupla 2 vencedora por 12 a 0**. Após parar o processo Uvicorn e iniciar outro com o mesmo arquivo SQLite, as quatro credenciais consultaram o mesmo resultado.
- **RNF-002:** em loopback, com quatro clientes HTTP, foram medidas 100 ações válidas (90 jogadas e 10 respostas), da requisição à resposta completa. O **p95 foi 12,36 ms**, abaixo de 500 ms. O tempo é local, não uma garantia para outro ambiente.
