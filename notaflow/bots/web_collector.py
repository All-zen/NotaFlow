"""Coletor web (Selenium) do portal-alvo: loga, lista faturas, baixa PDFs e enfileira.

WebDriverWait em tudo, zero sleep fixo. Os erros brutos do Selenium (TimeoutException por loading/
popup) e do requests (500 do modo caos) sao TRADUZIDOS para ErroResiliente aqui, pra o @com_retry
de fato disparar. Download via requests reaproveitando os cookies do Selenium e validado por assinatura."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urljoin

from ..core.arquivos import extensao_por_assinatura
from ..core.db import conectar
from ..core.logging_setup import get_logger
from ..core.models import Source, Target
from ..core.queue import enfileirar
from ..core.retry import ElementoNaoEncontrado, PopupInesperado, TelaCarregando, com_retry

log = get_logger("collector")

RETRY_WEB = (PopupInesperado, ElementoNaoEncontrado, TelaCarregando)


def _extrair_hrefs(html: str) -> list[str]:
    """Parse puro do HTML do portal (testavel sem navegador): os links de PDF (a.pdf)."""
    from bs4 import BeautifulSoup

    return [a["href"] for a in BeautifulSoup(html, "html.parser").select("a.pdf")]


def _navegador(headless: bool):
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from webdriver_manager.chrome import ChromeDriverManager

    opcoes = webdriver.ChromeOptions()
    if headless:
        opcoes.add_argument("--headless=new")
    opcoes.add_argument("--window-size=1200,900")
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opcoes)


@com_retry(excecoes=RETRY_WEB, tentativas=3)
def _fechar_popup(driver) -> None:
    # decorado: clicar num modal que reaparece/some lanca WebDriverException; aqui isso vira
    # PopupInesperado e o retry tenta de novo, valendo nas duas chamadas (em _listar e no loop)
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    try:
        for elemento in driver.find_elements(By.ID, "fechar-modal"):
            elemento.click()
            log.info("PopupInesperado -> fechado")
    except WebDriverException as e:
        raise PopupInesperado(f"popup interceptou o clique: {e}") from e


@com_retry(excecoes=RETRY_WEB, tentativas=3)
def _login(driver, url: str) -> None:
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as ec
    from selenium.webdriver.support.ui import WebDriverWait

    try:
        driver.get(urljoin(url, "/login"))
        espera = WebDriverWait(driver, 10)
        espera.until(ec.presence_of_element_located((By.ID, "usuario"))).send_keys("demo")
        driver.find_element(By.ID, "senha").send_keys("demo")
        driver.find_element(By.ID, "entrar").click()
        espera.until(ec.url_contains("/faturas"))
    except TimeoutException as e:
        raise TelaCarregando(f"login nao carregou a tempo: {e}") from e
    except WebDriverException as e:
        raise ElementoNaoEncontrado(f"login: elemento ausente: {e}") from e


@com_retry(excecoes=RETRY_WEB, tentativas=3)
def _listar(driver, url: str) -> list[str]:
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as ec
    from selenium.webdriver.support.ui import WebDriverWait

    try:
        driver.get(urljoin(url, "/faturas"))
        _fechar_popup(driver)
        WebDriverWait(driver, 10).until(ec.presence_of_element_located((By.ID, "faturas")))
        return _extrair_hrefs(driver.page_source)
    except TimeoutException as e:
        # loading lento, popup bloqueando o elemento ou 500 do modo caos caem aqui -> retry
        raise TelaCarregando(f"lista de faturas nao carregou: {e}") from e
    except WebDriverException as e:
        raise ElementoNaoEncontrado(f"lista de faturas: elemento ausente: {e}") from e


@com_retry(tentativas=3)  # default cobre ErroResiliente; o 500 do caos vira TelaCarregando abaixo
def _baixar(driver, url: str, href: str, destino: Path) -> Path | None:
    import requests
    from selenium.common.exceptions import WebDriverException

    try:
        cookies = {c["name"]: c["value"] for c in driver.get_cookies()}
        resp = requests.get(urljoin(url, href), cookies=cookies, timeout=30)
        resp.raise_for_status()
    except WebDriverException as e:
        raise TelaCarregando(f"sessao instavel ao baixar {href}: {e}") from e
    except requests.RequestException as e:
        raise TelaCarregando(f"download de {href} falhou: {e}") from e
    if extensao_por_assinatura(resp.content) is None:
        # 200 com HTML de erro, PDF truncado ou tipo inesperado -> nao enfileira lixo
        log.warning("descartado %s: conteudo nao e PDF/PNG/JPG", href)
        return None
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / Path(href).name
    arquivo.write_bytes(resp.content)
    return arquivo


def coletar(url: str = "http://localhost:5000", db_path: str | None = None, headless: bool = False) -> int:
    driver = _navegador(headless)
    enfileirados = 0
    try:
        _login(driver, url)
        hrefs = _listar(driver, url)
        log.info("portal listou %d fatura(s)", len(hrefs))
        conn = conectar(db_path)
        try:
            for href in hrefs:
                _fechar_popup(driver)
                arquivo = _baixar(driver, url, href, Path("downloads"))
                if arquivo is None:
                    continue
                job = enfileirar(conn, arquivo, source=Source.PORTAL, target=Target.EXCEL)
                enfileirados += 1
                log.info("job %s a partir de %s", job.id_curto, arquivo.name)
        finally:
            conn.close()
    finally:
        driver.quit()
    return enfileirados
