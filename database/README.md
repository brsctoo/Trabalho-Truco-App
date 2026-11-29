# Banco de dados — Truco Paulista

## Criar e verificar no PowerShell

Na raiz do repositório, use Python 3.11+ com `sqlite3` (sem dependências externas). O diretório pai do banco deve existir. Para criar um banco local reutilizável, execute `py -3 database/migrate.py .\truco.sqlite3`. O arquivo e seus auxiliares (`-journal`, `-wal`, `-shm`) ficam fora do Git.

Para verificar em um arquivo novo e descartável:

```powershell
$temp = Join-Path ([System.IO.Path]::GetTempPath()) ('truco-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temp | Out-Null
$db = Join-Path $temp 'truco.sqlite3'

py -3 database/migrate.py $db
if ($LASTEXITCODE -ne 0) { throw 'Falha na primeira migracao' }
py -3 database/migrate.py $db
if ($LASTEXITCODE -ne 0) { throw 'Falha na segunda migracao' }

@'
from contextlib import closing
import sqlite3
import sys

with closing(sqlite3.connect(sys.argv[1])) as db:
    db.execute('PRAGMA foreign_keys = ON')
    tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name <> 'schema_migrations' ORDER BY name")]
    count, = db.execute('SELECT count(*) FROM Carta').fetchone()
    violations = db.execute('PRAGMA foreign_key_check').fetchall()
    print(f'Tabelas do dominio ({len(tables)}): {", ".join(tables)}')
    print(f'Cartas: {count}')
    print(f'foreign_key_check: {violations}')
    assert tables == 'Carta Distribuicao Dupla Jogada Jogador Mao Partida Pedido Rodada Sala'.split()
    assert count == 40 and not violations
'@ | py -3 - $db
if ($LASTEXITCODE -ne 0) { throw 'Falha na verificacao do banco' }

py -3 database/test_database.py -v
if ($LASTEXITCODE -ne 0) { throw 'Falha nos testes de integracao' }
Remove-Item -LiteralPath $db
Remove-Item -LiteralPath $temp
```

O teste automatizado usa seus próprios arquivos temporários. Ele verifica o conteúdo exato do catálogo antes da segunda execução, além das restrições, do histórico, da reabertura do arquivo e do rollback de uma migração com falha.

### Resultados observados

Executado em Linux, com `python3` (Python 3.14.7, SQLite 3.53.1), usando os mesmos scripts e consultas:

- Primeira execução: `001_criar_esquema.sql` e `002_catalogo_cartas.sql` aplicadas. Dez tabelas de domínio, mais `schema_migrations`; 40 cartas e `foreign_key_check: []`.
- Segunda execução: `Nenhuma migração pendente.`; catálogo ainda com 40 cartas; versões registradas `1` e `2`.
- Três testes de integração passaram. O SQLite rejeitou FK inexistente, assento duplicado, apelido duplicado, segunda partida na sala, carta repetida na mão, distribuição reutilizada, ordem de jogada duplicada e segundo pedido pendente na mesma mão.
- O cenário de teste registrou Truco respondido com aumento e, ao consultar o Seis pendente, encontrou valor aceito `3`, valor proposto `6` e a contraproposta atribuída à dupla que aumentou. Após a corrida e a reabertura do arquivo, os dois pedidos continuaram no histórico e o resultado foi **dupla 1 vencedora, 13 a 0** (10 pontos prévios simulados, mais 3 da corrida).
- A migração com erro reverteu tanto a criação de tabela quanto a alteração de dados; a versão com falha não foi registrada e a versão anterior permaneceu aplicada. Um `COMMIT` dentro do SQL também foi rejeitado e revertido.

## Contrato para o backend

**Ative `PRAGMA foreign_keys = ON` em cada conexão**, inclusive no pool, antes de abrir uma transação. Confirme `PRAGMA foreign_keys` retornando `1`. As migrações são aplicadas em ordem numérica; cada SQL e sua entrada em `schema_migrations` são confirmados juntos. Se uma versão falhar, o script retorna código diferente de zero e informa o arquivo. Não edite versões já aplicadas: adicione a próxima versão `NNN_nome.sql`, sem comandos de controle de transação. Execute as migrações antes de servir requisições.

### Literais persistidos

| Campo | Valores |
|---|---|
| `Sala.estado` | `espera` (padrão), `em_jogo`, `encerrada` |
| `Partida.estado` | `ativa` (padrão), `encerrada` |
| `Mao.estado` | `ativa` (padrão), `vencida`, `empatada` |
| `Rodada.estado` | `aberta` (padrão), `vencida`, `empatada` |
| `Pedido.estado` | `pendente` (padrão), `resolvido` |
| `Pedido.resposta` | `NULL` enquanto pendente; `aceitar`, `correr`, `aumentar` quando resolvido |

`Pedido.respondente_id` segue a mesma regra de nulidade de `resposta`. `Mao.vencedora_id` e `Rodada.vencedora_id` só são preenchidos no estado `vencida`. `Partida.vencedor_id` fica `NULL` até a partida ser `encerrada`, estado em que `jogador_turno_id` deve ficar `NULL`. Durante um pedido pendente, preserve o jogador da vez para retomar o turno. Os IDs de `Carta` são identificadores, não indicam força; compare `valor` e `naipe` segundo RN-004.

### O que o SQLite garante

- Chaves primárias, existência das referências simples, campos obrigatórios, domínios/ranges e coerência local entre estado e campos opcionais. Não há exclusão em cascata.
- Código único; assento e apelido únicos por sala, com comparação exata do apelido; uma partida por sala. Assentos `1–4` e sua unicidade também limitam cada sala a quatro jogadores.
- Duplas `1` e `2` únicas por partida, pontos inteiros não negativos sem teto em 12, número de mão único por partida e rodada `1–3` única por mão.
- Par valor/naipe único; cada carta aparece uma vez por mão e pode voltar em outra. Cada distribuição pode ser usada em no máximo uma jogada; ordem `1–4` única por rodada. Uma carta está jogada se existe uma `Jogada` com seu `distribuicao_id`; não há flag duplicada.
- Duplas autora e desafiada distintas; propostas nos pares `1→3`, `3→6`, `6→9`, `9→12`, sem `aumentar` no Doze. O índice único parcial `pedido_um_pendente_por_mao` limita só as linhas pendentes; pedidos resolvidos permanecem no histórico.

### O que o backend valida em transação

| Invariante | Implementação no backend |
|---|---|
| Pertencimento à mesma partida | FKs simples não cruzam o contexto: valide que turno e jogadores pertencem à sala da partida, que suas duplas e as duplas vencedoras/autora/desafiada pertencem à partida, que o respondente integra a dupla desafiada e que distribuição e rodada da jogada pertencem à mesma mão. |
| Início exclusivo | Valide a identidade do anfitrião, a sala em `espera` e os quatro assentos ocupados. Crie a partida, as duplas (1 e 3; 2 e 4), atribua os jogadores, atualize a sala e abra a primeira mão e rodada na mesma transação. Criação e entrada também validam identidade, vagas, estado e apelidos; garanta um único anfitrião, no assento 1. |
| Distribuição | Embaralhe e grave exatamente três cartas distintas para cada jogador e uma vira fora das doze distribuídas, na abertura da mão. Sorteie o primeiro assento; nas mãos seguintes avance o assento de abertura anterior. |
| Turno e resolução | Valide partida/mão/rodada ativas, turno, dono da carta, uma jogada por jogador na rodada e ausência de pedido pendente. Resolva força, manilhas, abertura seguinte e desempates segundo RN-003–005. Não aceite ações de jogo após encerramento. |
| Primeira resposta válida | Confira pedido pendente, respondente da dupla desafiada e escala; altere com `WHERE id = ? AND estado = 'pendente'`. Só prossiga se uma linha foi alterada. Pedir Truco inicialmente exige o turno e mão ainda valendo 1; aceitar sem contraproposta fecha a negociação na mão. |
| Pontuação única por mão | Feche a mão com `WHERE id = ? AND estado = 'ativa'` e só pontue se uma linha mudou. Na mesma transação, some o valor aceito se houver vencedora, atualize a partida e a sala se atingir **12 ou mais**, ou abra a próxima mão. Em empate, não some pontos. |

Abra uma transação de escrita (por exemplo, `BEGIN IMMEDIATE`) antes das leituras que determinam a ação. Valide a versão apresentada, se aplicável, e incremente `Partida.versao` uma vez por mutação: `UPDATE Partida SET versao = versao + 1 WHERE id = ? AND versao = ?`. Se nenhuma linha for alterada, faça rollback e sinalize conflito; não reaplique uma ação com estado obsoleto. As mudanças de turno, histórico, placar e versão devem ficar no mesmo commit.

**Exemplo da contraproposta:** A pede Truco (`valor_anterior=1`, `valor_proposto=3`, autora A). Se B responde `aumentar`, resolva o pedido original com `respondente_id`, atualize `Mao.valor_aceito` para `3` e insira o novo pedido com autora B, desafiada A, `valor_anterior=3` e `valor_proposto=6`. Resolva o pedido antigo antes de inserir o novo para respeitar o índice parcial. Se A responde `correr`, encerre a mão com B vencedora e some **3**, nunca 6. Se A aceita, a mão passa a valer 6 e retoma o turno. Faça cada resposta inteira em uma transação.

Nas consultas, autentique o jogador (guarde somente o `hash_acesso`, nunca o segredo em claro) e confira o vínculo. Exponha a vira e as cartas jogadas, mas envie as ainda não jogadas só ao dono. Para o resultado final, consulte `Partida.vencedor_id` e as duas linhas de `Dupla` após o encerramento; não recalcule o placar pelas jogadas.

Referências consultadas no [repositório de documentação](https://github.com/brsctoo/Trabalho-Truco/tree/d9397de/docs): `mapas/dados.md`, `regras-de-negocio/regras-de-negocio.md`, `requisitos-funcionais/requisitos-funcionais.md` e `casos-de-uso/casos-de-uso.md`.
