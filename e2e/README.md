# Validação integrada

A suíte do banco e do backend continua separada. Os testes em e2e/ abrem o
Chromium com a interface, a API HTTP e um SQLite descartável. Os servidores
usam portas livres e os dados de teste ficam fora do banco da aplicação.

Na raiz do repositório, em PowerShell:

~~~powershell
py -3 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-dev.txt "playwright>=1.52,<2"
& $python -m playwright install chromium

& $python database/test_database.py -v
& $python -m pytest -q -s tests
& $python -m pytest -q e2e
~~~

Os testes integrados exercitam os dois formatos em 360 px e 1280 px.
Verificam sala, início pelo anfitrião, isolamento das mãos, uso do teclado,
execução de uma jogada, negociação até Doze, corrida e resultado em todas
as sessões. O cenário da mão na escura prepara um banco descartável em
11 a 11 e verifica o verso das cartas, a vira visível e o bloqueio do Truco.

O teste de persistência após reinício e a medição de p95 do RNF-002 continuam
na suíte do backend. Registre a saída real das três suítes e a medição no PR.

