"""Logica pura dos bots, testavel sem Windows/Selenium (a 'ultima milha' do RPA)."""

from notaflow.bots.desktop_entry import _valor
from notaflow.bots.web_collector import _extrair_hrefs


def test_extrai_apenas_links_de_pdf():
    html = (
        "<table>"
        '<a class="pdf" href="/faturas/a.pdf">a</a>'
        '<a href="/outro">ignorar</a>'
        '<a class="pdf" href="/faturas/b.pdf">b</a>'
        "</table>"
    )
    assert _extrair_hrefs(html) == ["/faturas/a.pdf", "/faturas/b.pdf"]


def test_sem_links_de_pdf():
    assert _extrair_hrefs("<p>sem faturas aqui</p>") == []


def test_valor_desktop_em_formato_br():
    assert _valor(1234.5) == "1234,50"
    assert _valor(0) == "0,00"
    assert _valor(None) == ""
