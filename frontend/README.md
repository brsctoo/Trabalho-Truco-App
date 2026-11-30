# Frontend do Truco Paulista

Interface em HTML, CSS e JavaScript. Abra dois terminais na raiz do repositório.

## Banco e API

Execute no PowerShell com Python 3.11 ou superior:

```powershell
py -3 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python database/migrate.py .\truco.sqlite3
$env:TRUCO_DB = Join-Path (Get-Location) 'truco.sqlite3'
& $python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

## Interface

No segundo terminal:

```powershell
& .\.venv\Scripts\python.exe -m http.server 5173 --bind 127.0.0.1 --directory frontend
```

Abra http://127.0.0.1:5173. Para outra URL de API, ajuste a metatag `truco-api` no `index.html` e inclua a origem exata da interface na variável `TRUCO_ORIGENS` do backend.

## Jogar

Crie uma sala, copie o convite e abra o link em três abas novas ou navegadores separados. Use um apelido diferente em cada sessão. O anfitrião inicia com os quatro assentos ocupados. Use Tab e Enter ou Espaço para jogar ou responder a pedidos. Cada aba guarda sua própria credencial.

O servidor controla as regras e distribui a visão da mesa por jogador. A interface atualiza a mesa em caso de conflito de versão. Sair da mesa apaga o acesso da aba, e a vaga continua reservada no servidor.

## Modos e regras

Na criação, escolha Duelo 1x1 ou Duplas 2x2. A sala mostra a quantidade de assentos do formato escolhido. O placar e os avisos de rodada e mão usam os nomes no duelo e as duplas no 2x2.

Para testar o Seis posterior, aceite um Truco e jogue até a vez da dupla que aceitou. Quando a API liberar a ação, aparece **Pedir Seis**. Em 11 a 11, a interface mostra a mão na escura, com a vira aberta e as cartas privadas fechadas. Clique ou use Enter para revelar uma carta ao jogá-la. Essa mão vale um ponto e não permite pedidos.
