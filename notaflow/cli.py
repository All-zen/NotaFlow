from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .core.ambiente import poppler_bin as _poppler_bin
from .core.ambiente import tessdata_dir as _tessdata_usuario
from .core.db import caminho_db, conectar, init_db
from .core.logging_setup import configurar_logging, console


def _init_db(args) -> int:
    conn = conectar(args.db)
    init_db(conn)
    conn.close()
    console.print(f"Banco de dados pronto: {caminho_db(args.db)}")
    return 0


def _worker(args) -> int:
    from .core.queue import worker_loop
    from .pipeline import montar_handlers

    conn = conectar(args.db)
    init_db(conn)
    console.print("Worker em execução. Pressione Ctrl+C para encerrar.")
    try:
        worker_loop(conn, montar_handlers())
    except KeyboardInterrupt:
        console.print("Worker encerrado.")
    return 0


def _api(args) -> int:
    import uvicorn

    from .api.main import criar_app

    uvicorn.run(criar_app(args.db), host=args.host, port=args.port)
    return 0


def _portal(args) -> int:
    from .demo_portal import criar_portal

    criar_portal(samples_dir=args.samples, chaos=args.chaos).run(host=args.host, port=args.port)
    return 0


def _painel(args) -> int:
    from .ui.painel import iniciar

    iniciar(args.api)
    return 0


def _esperar_http(url: str, timeout: float = 25.0) -> bool:
    import requests

    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        try:
            requests.get(url, timeout=2)
            return True
        except requests.RequestException:
            time.sleep(0.5)
    return False


def _demo(args) -> int:
    from .bots.web_collector import coletar
    from .demo_data import gerar_samples
    from .ui.painel import iniciar

    db = str(Path("notaflow.db").resolve())
    env = {**os.environ, "NOTAFLOW_DB": db}
    conn = conectar(db)
    init_db(conn)
    conn.close()

    if not list(Path(args.samples).glob("*.pdf")):
        console.print("Gerando faturas de exemplo...")
        gerar_samples(args.samples)

    procs: list[subprocess.Popen] = []

    def lancar(*cmd: str) -> None:
        procs.append(subprocess.Popen([sys.executable, "-m", "notaflow", *cmd], env=env))

    portal_cmd = ["portal", "--samples", args.samples]
    if args.chaos:
        portal_cmd.append("--chaos")
    lancar(*portal_cmd)
    lancar("api")
    lancar("worker")

    try:
        console.print("Iniciando portal, API e worker...")
        _esperar_http("http://127.0.0.1:5000/login")
        _esperar_http("http://127.0.0.1:8000/health")
        console.print("Coletando as faturas do portal...")
        coletar(url="http://127.0.0.1:5000", db_path=db, headless=args.headless)
        console.print("Abrindo o painel. Feche a janela para encerrar a demonstração.")
        iniciar("http://127.0.0.1:8000", pular_onboarding=True)
    finally:
        for p in procs:
            p.terminate()
    return 0


def _tesseract_tem_por() -> bool:
    try:
        saida = subprocess.run(
            ["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10
        )
        return "por" in saida.stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False


def _chrome_instalado() -> bool:
    if any(shutil.which(n) for n in ("chrome", "google-chrome", "chromium", "chromium-browser")):
        return True
    candidatos = (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    )
    return any(Path(p).exists() for p in candidatos)


def _excel_instalado() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Excel.Application").Close()
        return True
    except OSError:
        return False


def _doctor(args) -> int:
    tem_tess = bool(shutil.which("tesseract"))
    checagens = [
        ("Tesseract OCR", tem_tess, "winget install UB-Mannheim.TesseractOCR"),
        ("  - idioma português ('por')", tem_tess and _tesseract_tem_por(),
         "execute `notaflow setup` para baixar o idioma automaticamente"),
        ("Poppler (leitor de PDF)", bool(shutil.which("pdftoppm")), "winget install oschwartz10612.Poppler"),
        ("Google Chrome (automação web)", _chrome_instalado(), "winget install Google.Chrome"),
    ]
    if sys.platform == "win32":
        checagens.append(("Microsoft Excel (lançamento via COM)", _excel_instalado(),
                          "instale o Microsoft Excel (necessário apenas para o destino Excel)"))

    console.print("[bold]NotaFlow - verificação de pré-requisitos[/bold]\n")
    pendentes = 0
    for nome, ok, dica in checagens:
        if ok:
            console.print(f"  [green]instalado[/green]  {nome}")
        else:
            pendentes += 1
            console.print(f"  [red]pendente [/red]  {nome}\n              Instale com: {dica}")
    if pendentes:
        console.print(f"\n[yellow]{pendentes} item(ns) pendente(s).[/yellow] "
                      "Instale-os automaticamente com `notaflow setup`.")
    else:
        console.print("\n[green]Ambiente pronto. Execute `notaflow demo`.[/green]")
    return 1 if pendentes else 0


def _winget_instalar(winget_id: str, nome: str) -> bool:
    console.print(f"[cyan]Instalando {nome}...[/cyan] Autorize a solicitação do Windows, se ela aparecer.")
    try:
        r = subprocess.run(
            ["winget", "install", "-e", "--id", winget_id,
             "--accept-package-agreements", "--accept-source-agreements"],
            timeout=900,
        )
    except (OSError, subprocess.SubprocessError) as e:
        console.print(f"[red]Não foi possível instalar {nome}: {e}[/red]")
        return False
    if r.returncode == 0:
        console.print(f"[green]{nome} instalado com sucesso.[/green]")
        return True
    console.print(f"[yellow]{nome}: o winget retornou o código {r.returncode} (possivelmente já instalado).[/yellow]")
    return False


def _provisionar_idioma_por() -> bool:
    destino = _tessdata_usuario()
    destino.mkdir(parents=True, exist_ok=True)
    prog = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tessdata"
    for nome in ("eng.traineddata", "osd.traineddata"):
        if (prog / nome).exists() and not (destino / nome).exists():
            try:
                shutil.copy2(prog / nome, destino / nome)
            except OSError:
                pass
    alvo = destino / "por.traineddata"
    if alvo.exists():
        return True
    import urllib.request

    console.print("[cyan]Baixando o idioma português do OCR...[/cyan]")
    try:
        urllib.request.urlretrieve(
            "https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata", alvo
        )
        return True
    except OSError as e:
        console.print(f"[red]Falha ao baixar o idioma português: {e}[/red]")
        return False


def _set_env_usuario(nome: str, valor: str) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_ALL_ACCESS) as k:
        winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)


def _append_path_usuario(novo: str) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_ALL_ACCESS) as k:
        try:
            atual, _ = winreg.QueryValueEx(k, "Path")
        except OSError:
            atual = ""
        partes = [p for p in atual.split(";") if p]
        if novo not in partes:
            partes.append(novo)
            winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(partes))


def _broadcast_env() -> None:
    # avisa o Windows que as variaveis de ambiente mudaram (terminais novos ja pegam)
    try:
        import ctypes

        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0, 1000, None)
    except Exception:  # noqa: BLE001 - broadcast e best-effort
        pass


def _setup(args) -> int:
    if sys.platform != "win32":
        console.print("A configuração automática está disponível apenas no Windows. "
                      "Instale Tesseract, Poppler e Chrome manualmente.")
        return 1
    console.print("[bold]NotaFlow - configuração do ambiente[/bold]\n")
    if not shutil.which("winget"):
        console.print("[red]'winget' não encontrado.[/red] Atualize o 'Instalador de Aplicativo' "
                      "pela Microsoft Store e execute novamente.")
        return 1

    prog_tess = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
    if not shutil.which("tesseract") and not prog_tess.exists():
        _winget_instalar("UB-Mannheim.TesseractOCR", "Tesseract OCR")
    if prog_tess.exists():
        _append_path_usuario(str(prog_tess.parent))
    if not shutil.which("pdftoppm") and not _poppler_bin():
        _winget_instalar("oschwartz10612.Poppler", "Poppler (leitor de PDF)")
    if not _chrome_instalado():
        _winget_instalar("Google.Chrome", "Google Chrome")

    _provisionar_idioma_por()
    _set_env_usuario("TESSDATA_PREFIX", str(_tessdata_usuario()))
    _broadcast_env()

    # ambiente desta sessao, pra o doctor abaixo refletir o que acabou de ser instalado
    os.environ["TESSDATA_PREFIX"] = str(_tessdata_usuario())
    extra = [str(prog_tess.parent)] if prog_tess.exists() else []
    if pop := _poppler_bin():
        extra.append(pop)
    if extra:
        os.environ["PATH"] = os.pathsep.join(extra) + os.pathsep + os.environ.get("PATH", "")

    console.print("\n[bold]Conferindo o ambiente...[/bold]")
    rc = _doctor(args)
    if rc == 0:
        console.print("\n[green]Ambiente pronto.[/green] Abra o NotaFlow pelo iniciar-demo ou iniciar.")
    else:
        console.print("\n[yellow]Configuração incompleta.[/yellow] Verifique os itens acima "
                      "(pode ser necessário reiniciar o computador).")
    return rc


def _parser() -> argparse.ArgumentParser:
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--db", default=None, help="caminho do SQLite (padrão: $NOTAFLOW_DB ou notaflow.db)")

    p = argparse.ArgumentParser(prog="notaflow", description="NotaFlow — RPA + IA local para faturas")
    p.add_argument("--version", action="version", version=f"notaflow {__version__}")
    sub = p.add_subparsers(dest="comando")

    sub.add_parser("doctor", help="verifica os pré-requisitos e indica como instalar").set_defaults(func=_doctor)
    p_setup = sub.add_parser("setup", help="instala automaticamente as dependências e configura o ambiente")
    p_setup.set_defaults(func=_setup)
    sub.add_parser("init-db", parents=[comum], help="cria as tabelas no banco").set_defaults(func=_init_db)
    sub.add_parser("worker", parents=[comum], help="processa a fila até ser interrompido").set_defaults(func=_worker)

    api = sub.add_parser("api", parents=[comum], help="inicia a API (FastAPI)")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    api.set_defaults(func=_api)

    portal = sub.add_parser("portal", parents=[comum], help="inicia o portal de demonstração (alvo simulado)")
    portal.add_argument("--host", default="127.0.0.1")
    portal.add_argument("--port", type=int, default=5000)
    portal.add_argument("--samples", default="samples")
    portal.add_argument("--chaos", action="store_true", help="injeta atraso, pop-up e erros 500 aleatórios")
    portal.set_defaults(func=_portal)

    painel = sub.add_parser("painel", parents=[comum], help="abre o painel de supervisão")
    painel.add_argument("--api", default="http://localhost:8000")
    painel.set_defaults(func=_painel)

    demo = sub.add_parser("demo", parents=[comum], help="executa o fluxo completo (portal + API + worker + painel)")
    demo.add_argument("--samples", default="samples")
    demo.add_argument("--chaos", action="store_true")
    demo.add_argument("--headless", action="store_true", help="Selenium sem abrir a janela do Chrome")
    demo.set_defaults(func=_demo)
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    comando = getattr(args, "comando", None) or "cli"
    # um log por comando: o `demo` sobe portal/api/worker em processos separados e a rotacao do
    # RotatingFileHandler no mesmo arquivo nao e segura entre processos
    configurar_logging(arquivo=f"logs/notaflow-{comando}.log")
    if not getattr(args, "func", None):
        _parser().print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
