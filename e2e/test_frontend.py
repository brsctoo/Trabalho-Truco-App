"""Validação no Chromium com frontend, API HTTP e SQLite reais."""
from contextlib import closing
from pathlib import Path
import sqlite3
from time import monotonic, sleep

import pytest
from playwright.sync_api import expect, sync_playwright

from database.migrate import migrate
from tests.test_servidor import servidor


@pytest.fixture
def jogo_web(tmp_path):
    banco = tmp_path / "mesa.sqlite3"
    migrate(banco)
    with servidor(banco, aplicacao="e2e.aplicacao:app") as clientes, sync_playwright() as playwright:
        endereco = str(clientes[0].base_url).rstrip("/")
        browser = playwright.chromium.launch(timeout=15_000)
        try:
            yield banco, endereco, browser
        finally:
            browser.close()


def abrir_sala(jogo_web, capacidade, largura):
    _, frontend, browser = jogo_web
    paginas = []
    for _ in range(capacidade):
        contexto = browser.new_context(viewport={"width": largura, "height": 850})
        pagina = contexto.new_page()

        paginas.append(pagina)

    anfitriao = paginas[0]
    anfitriao.goto(frontend)
    formato = "Duelo 1x1" if capacidade == 2 else "Duplas 2x2"
    anfitriao.locator(".modo-opcao").get_by_text(formato, exact=True).click()
    anfitriao.get_by_label("Seu apelido").fill("Ana")
    anfitriao.get_by_role("button", name="Criar minha sala").click()
    expect(anfitriao.locator(".convite code")).to_be_visible()
    codigo = anfitriao.locator(".convite code").inner_text()
    iniciar = anfitriao.get_by_role("button", name="Iniciar partida")
    expect(iniciar).to_be_disabled()
    for pagina, apelido in zip(paginas[1:], ["Bia", "Caio", "Dani"]):
        pagina.goto(frontend + "/?sala=" + codigo)
        pagina.get_by_label("Seu apelido").fill(apelido)
        pagina.get_by_role("button", name="Entrar na mesa").click()
        expect(pagina.locator(".convite code")).to_have_text(codigo)
    expect(anfitriao.get_by_text(f"{capacidade} de {capacidade} na mesa")).to_be_visible()
    iniciar.click()
    for pagina in paginas:
        expect(pagina.locator(".cartas-mao .carta")).to_have_count(3)
        assert pagina.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return paginas


def achar_acao(paginas, localizar):
    limite = monotonic() + 10
    while monotonic() < limite:
        for pagina in paginas:
            alvo = localizar(pagina).first
            if alvo.is_visible() and alvo.is_enabled():
                return pagina, alvo
        sleep(.06)
    pytest.fail("A ação esperada não apareceu em nenhuma sessão")


def ativar_por_teclado(pagina, alvo):
    pagina.locator("body").click(position={"x": 2, "y": 2})
    for _ in range(35):
        pagina.keyboard.press("Tab")
        if alvo.evaluate("(elemento) => elemento === document.activeElement"):
            pagina.keyboard.press("Enter")
            return
    pytest.fail("O botão ficou inacessível por Tab")


def botao(paginas, nome):
    return achar_acao(paginas, lambda pagina: pagina.get_by_role("button", name=nome, exact=True))


@pytest.mark.parametrize(("capacidade", "largura"), [(2,360), (2,1280), (4,360), (4,1280)])
def test_partida_completa_no_navegador(jogo_web, capacidade, largura):
    paginas = abrir_sala(jogo_web, capacidade, largura)
    maos = set()
    for pagina in paginas:
        privada = pagina.locator(".cartas-mao .carta").evaluate_all(
            "(cartas) => cartas.map(c => c.getAttribute('aria-label').replace(/^Jogar /,''))"
        )
        maos.update(privada)
    assert len(maos) == capacidade * 3
    pagina, carta = achar_acao(paginas, lambda p: p.locator(".cartas-mao button[data-carta]"))
    ativar_por_teclado(pagina, carta)
    for pagina in paginas:
        expect(pagina.locator(".feltro .lugar .carta")).to_have_count(1)

    for mao in range(1, 4):
        for rotulo in ("Pedir Truco", "Pedir Seis", "Pedir Nove", "Pedir Doze", "Correr"):
            if rotulo == "Correr":
                pagina, acao = achar_acao(
                    paginas,
                    lambda p: p.locator(".pedido")
                    .filter(has=p.get_by_role("heading", name="Doze", exact=True))
                    .get_by_role("button", name="Correr", exact=True),
                )
            else:
                pagina, acao = botao(paginas, rotulo)
            ativar_por_teclado(pagina, acao)
        expect(paginas[0].locator(".desfechos strong, .fim .ultima-mao").get_by_text(f"venceu a mão {mao} e ganhou 9 pontos", exact=False)).to_be_visible()
        if paginas[0].locator(".fim").is_visible():
            break
    for pagina in paginas:
        expect(pagina.locator(".fim h1")).to_contain_text("venceu!")
        expect(pagina.locator(".fim .placar")).to_contain_text("18")
        assert pagina.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_mao_escura_no_navegador(jogo_web):
    banco, _, _ = jogo_web
    paginas = abrir_sala(jogo_web, 2, 360)
    # Prepara o placar de entrada sem depender do sorteio de partidas anteriores.
    # A partir de 11 a 11, todas as ações voltam a passar pelo navegador e API.
    with closing(sqlite3.connect(banco)) as db, db:
        db.execute("UPDATE Dupla SET pontos = 11")
    for pagina in paginas:
        expect(pagina.get_by_text("Mão na escura · 11 a 11")).to_be_visible()
        expect(pagina.locator(".cartas-mao .carta.fechada")).to_have_count(3)
        expect(pagina.locator(".vira .carta")).to_be_visible()
        expect(pagina.get_by_role("button",name="Pedir Truco")).to_have_count(0)
    pagina, carta = achar_acao(paginas, lambda p: p.get_by_role("button",name="Jogar carta fechada 1"))
    ativar_por_teclado(pagina, carta)
    for pagina in paginas:
        expect(pagina.locator(".feltro .lugar .carta:not(.fechada)")).to_have_count(1)



def test_seis_depois_do_aceite_no_navegador(jogo_web):
    paginas = abrir_sala(jogo_web, 2, 1280)
    autor, truco = botao(paginas, "Pedir Truco")
    ativar_por_teclado(autor, truco)
    desafiante, aceitar = botao(paginas, "Aceitar")
    assert desafiante is not autor
    ativar_por_teclado(desafiante, aceitar)
    carta = autor.locator(".cartas-mao button[data-carta]").first
    expect(carta).to_be_visible()
    expect(autor.get_by_role("button", name="Pedir Seis")).to_have_count(0)
    ativar_por_teclado(autor, carta)
    seis = desafiante.get_by_role("button", name="Pedir Seis")
    expect(seis).to_be_visible()
    ativar_por_teclado(desafiante, seis)
    correr = autor.get_by_role("button", name="Correr")
    expect(correr).to_be_visible()
    ativar_por_teclado(autor, correr)
    for pagina in paginas:
        expect(pagina.locator(".desfechos strong, .fim .ultima-mao").get_by_text("venceu a mão 1 e ganhou 3 pontos", exact=False)).to_be_visible()
