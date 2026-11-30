# Truco Paulista — Aplicação

Implementação da mesa web privada em duelos 1x1 ou partidas em duplas 2x2, com frontend web, API REST e SQLite.

[Documentação do projeto](https://github.com/brsctoo/Trabalho-Truco)

[Banco SQLite: migrações, verificação e integração com o backend](database/README.md)

[Backend: executar a API, contrato do frontend e verificações](backend/README.md)

## Como rodar

Use **Git**, **PowerShell** e **Python 3.11 ou superior** com SQLite 3.35 ou superior. Execute os comandos na pasta da aplicação.

### Terminal 1 — Banco e API

```powershell
git clone https://github.com/brsctoo/Trabalho-Truco-App.git
Set-Location Trabalho-Truco-App
py -3 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python database/migrate.py .\truco.sqlite3
$env:TRUCO_DB = Join-Path (Get-Location) 'truco.sqlite3'
& $python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Deixe a API rodando. O banco é o arquivo `truco.sqlite3` aberto pela própria aplicação. A documentação interativa da API fica em [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

### Terminal 2 — Interface

Abra outro PowerShell na pasta `Trabalho-Truco-App`.

```powershell
& .\.venv\Scripts\python.exe -m http.server 5173 --bind 127.0.0.1 --directory frontend
```

Abra [http://127.0.0.1:5173](http://127.0.0.1:5173). Na tela inicial, escolha **Duelo 1x1** ou **Duplas 2x2**, informe o apelido e crie a sala. Copie o convite e abra em uma aba nova para cada convidado, com apelidos diferentes. Quando todos os lugares estiverem ocupados, volte à aba do anfitrião e clique em **Iniciar partida**. Use Tab e Enter ou Espaço para jogar pelo teclado.

Esses comandos usam endereços locais. Para testar no mesmo computador, use duas abas no 1x1 ou quatro no 2x2.

## Participantes
**Bruno Rafael Comin Scheffel** - ra145098\
**José Luís Peres de Sousa** - ra145095
