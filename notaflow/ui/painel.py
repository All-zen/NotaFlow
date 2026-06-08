"""Painel Flet (tema Fluent escuro): assistente de configuracao na primeira execucao e, depois,
o painel de supervisao.

Assistente: boas-vindas, componentes (dispara `setup` por dentro), origem das faturas e destino no
ERP, em passos com transicao animada. As escolhas ficam em core/settings.

Painel: indicador de processamento ao vivo, cartoes de job com fade-in e hover, contadores por
estado, acoes humanas (Aprovar/Reprocessar) e a acao de entrada conforme a origem. Le tudo da API.

Notas de API (Flet 1.x): FilePicker e Service -> page.services; ElevatedButton virou ft.Button
(rotulo em `content`); pick_files/get_directory_path sao assincronos. NOTAFLOW_PAINEL_WEB=<porta>
serve via uvicorn (diagnostico)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import flet as ft
import requests

from ..core import ambiente, settings
from ..core.logging_setup import get_logger

log = get_logger("painel")

API_PADRAO = "http://localhost:8000"

# --- paleta Fluent escura ---
ACCENT = "#2899F5"
BG = "#17171C"
SURFACE = "#23232B"
SURFACE_2 = "#2B2B35"
BORDA = ft.Colors.with_opacity(0.08, ft.Colors.WHITE)
BORDA_FORTE = ft.Colors.with_opacity(0.16, ft.Colors.WHITE)
TXT = ft.Colors.WHITE
TXT_FRACO = ft.Colors.with_opacity(0.55, ft.Colors.WHITE)

CORES = {
    "RECEBIDO": "#5B9BD5",
    "OCR_EM_ANDAMENTO": "#4FC3F7",
    "EXTRAIDO": "#4DD0E1",
    "VALIDADO": "#4DB6AC",
    "LANCANDO": "#FFB74D",
    "CONCLUIDO": "#66BB6A",
    "REVISAO_HUMANA": "#FFA726",
    "RETENTANDO": "#BA68C8",
    "FALHOU": "#EF5350",
}
ATIVOS = {"RECEBIDO", "OCR_EM_ANDAMENTO", "EXTRAIDO", "VALIDADO", "LANCANDO", "RETENTANDO"}

ROTULO_ORIGEM = {"upload": "Envio manual", "portal": "Portal web", "pasta": "Pasta do computador"}
ROTULO_DESTINO = {"excel": "Excel", "desktop": "Aplicativo desktop", "sap_mock": "SAP (demonstração)"}
OPCOES_ORIGEM = [
    ("upload", ft.Icons.UPLOAD_FILE, "Envio manual", "Eu envio o PDF pelo painel"),
    ("portal", ft.Icons.CLOUD_DOWNLOAD, "Portal web", "O robô baixa as faturas automaticamente"),
    ("pasta", ft.Icons.FOLDER_OPEN, "Pasta do computador", "Importa os PDFs de uma pasta"),
]
OPCOES_DESTINO = [
    ("excel", ft.Icons.TABLE_CHART, "Excel", "Lança numa planilha (via COM)"),
    ("desktop", ft.Icons.DESKTOP_WINDOWS, "Aplicativo desktop", "Digita na tela (automação)"),
    ("sap_mock", ft.Icons.BUSINESS, "SAP", "Integração demonstrativa"),
]


def _total(valor) -> str:
    return f"R$ {valor:,.2f}" if isinstance(valor, int | float) else "—"


def iniciar(api_url: str = API_PADRAO, pular_onboarding: bool = False) -> None:
    def main(page: ft.Page):
        page.title = "NotaFlow"
        page.bgcolor = BG
        page.theme_mode = ft.ThemeMode.DARK
        page.theme = ft.Theme(color_scheme_seed=ACCENT, font_family="Segoe UI Variable Display")
        page.padding = 0
        page.scroll = ft.ScrollMode.AUTO
        cfg = settings.Config(onboarding_done=True, fonte="portal") if pular_onboarding else settings.carregar()
        fp = ft.FilePicker()
        page.services.append(fp)

        def ir_painel():
            _painel(page, api_url, cfg, fp)

        def ir_assistente():
            _assistente(page, api_url, cfg, fp, ir_painel)

        if cfg.onboarding_done:
            ir_painel()
        else:
            ir_assistente()

    porta = os.environ.get("NOTAFLOW_PAINEL_WEB")
    if porta and porta.isdigit():
        # serve o painel como app web (uvicorn sobre o ASGI do Flet); janela nativa e o padrao
        import uvicorn

        host = os.environ.get("NOTAFLOW_PAINEL_HOST", "127.0.0.1")
        uvicorn.run(ft.run(main, export_asgi_app=True), host=host, port=int(porta), log_level="warning")
    else:
        ft.run(main)


# ----------------------------------------------------------------- helpers visuais


def _garantir_picker(page: ft.Page, fp: ft.FilePicker) -> None:
    if fp not in page.services:
        page.services.append(fp)


def _montar(page: ft.Page, conteudo: ft.Control) -> None:
    # troca a tela com um fade-in suave
    page.clean()
    casca = ft.Container(content=conteudo, opacity=0, expand=True,
                         animate_opacity=ft.Animation(350, ft.AnimationCurve.EASE_OUT))
    page.add(casca)
    page.update()
    casca.opacity = 1
    page.update()


def _cartao(conteudo: ft.Control, padding: int = 24) -> ft.Container:
    return ft.Container(
        content=conteudo, padding=padding, border_radius=16, bgcolor=SURFACE,
        border=ft.Border.all(1, BORDA),
        shadow=ft.BoxShadow(blur_radius=30, color=ft.Colors.with_opacity(0.35, ft.Colors.BLACK),
                            offset=ft.Offset(0, 10)),
    )


def _botao_primario(texto: str, on_click, icone=ft.Icons.ARROW_FORWARD, disabled: bool = False) -> ft.Button:
    return ft.Button(content=texto, on_click=on_click, icon=icone, bgcolor=ACCENT, color=ft.Colors.WHITE,
                     disabled=disabled, elevation=0)


def _chip(estado: str, n: int) -> ft.Container:
    cor = CORES.get(estado, ACCENT)
    return ft.Container(
        content=ft.Row([
            ft.Container(width=8, height=8, border_radius=4, bgcolor=cor),
            ft.Text(f"{estado.replace('_', ' ').title()}", size=12, color=TXT),
            ft.Text(str(n), size=12, weight=ft.FontWeight.BOLD, color=cor),
        ], spacing=8, tight=True),
        padding=ft.Padding(12, 7, 12, 7), border_radius=20,
        bgcolor=ft.Colors.with_opacity(0.12, cor), border=ft.Border.all(1, ft.Colors.with_opacity(0.25, cor)),
    )


def _opcao_card(icone, titulo, descricao, selecionada, on_click) -> ft.Container:
    cor = ACCENT if selecionada else TXT_FRACO
    card = ft.Container(
        content=ft.Row([
            ft.Icon(icone, color=cor, size=26),
            ft.Column([ft.Text(titulo, weight=ft.FontWeight.W_600, color=TXT),
                       ft.Text(descricao, size=12, color=TXT_FRACO)], spacing=1, expand=True),
            ft.Icon(ft.Icons.CHECK_CIRCLE if selecionada else ft.Icons.RADIO_BUTTON_UNCHECKED, color=cor, size=22),
        ], spacing=14),
        padding=16, border_radius=12, on_click=on_click, ink=True,
        bgcolor=ft.Colors.with_opacity(0.12, ACCENT) if selecionada else SURFACE_2,
        border=ft.Border.all(1.5 if selecionada else 1, ACCENT if selecionada else BORDA),
        animate=ft.Animation(160, ft.AnimationCurve.EASE_OUT),
        animate_scale=ft.Animation(120, ft.AnimationCurve.EASE_OUT),
    )

    def hover(e):
        card.scale = 1.012 if e.data == "true" else 1.0
        card.update()

    card.on_hover = hover
    return card


# ----------------------------------------------------------------- assistente (onboarding)


def _assistente(page: ft.Page, api_url: str, cfg: settings.Config, fp: ft.FilePicker, ao_concluir,
                reconfig: bool = False) -> None:
    _garantir_picker(page, fp)
    # reconfig (botao Configurações) abre direto na origem: pula boas-vindas e componentes
    inicio = 2 if reconfig else 0
    estado = {"passo": inicio, "componentes_ok": False}

    progresso = ft.ProgressBar(value=0.05, color=ACCENT, bgcolor=BORDA, bar_height=4, border_radius=4)
    titulo = ft.Text(size=24, weight=ft.FontWeight.BOLD, color=TXT)
    subtitulo = ft.Text(size=13, color=TXT_FRACO)
    miolo = ft.AnimatedSwitcher(
        content=ft.Container(), transition=ft.AnimatedSwitcherTransition.FADE,
        duration=260, switch_in_curve=ft.AnimationCurve.EASE_OUT, switch_out_curve=ft.AnimationCurve.EASE_IN,
    )
    btn_voltar = ft.TextButton(content="Voltar", icon=ft.Icons.ARROW_BACK)
    btn_avancar = _botao_primario("Começar", None)

    # ---- passo: componentes ----
    saida = ft.ListView(height=150, spacing=1, auto_scroll=True, padding=8)
    status = ft.Row([ft.ProgressRing(width=18, height=18, color=ACCENT),
                     ft.Text("Verificando o ambiente…", color=TXT_FRACO)])
    btn_instalar = ft.Button(content="Instalar componentes", icon=ft.Icons.DOWNLOAD, bgcolor=ACCENT,
                             color=ft.Colors.WHITE, visible=False)

    def _executar(comando, ao_terminar):
        def tarefa():
            try:
                proc = subprocess.Popen(
                    comando, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", env=ambiente.env_subprocess(),
                )
            except OSError as e:
                saida.controls.append(ft.Text(f"erro: {e}", color=CORES["FALHOU"], size=11))
                page.update()
                ao_terminar(1)
                return
            for linha in proc.stdout:
                saida.controls.append(ft.Text(linha.rstrip(), size=11, color=TXT_FRACO, selectable=True))
                del saida.controls[:-200]
                page.update()
            ao_terminar(proc.wait())

        threading.Thread(target=tarefa, daemon=True).start()

    def _verificar():
        status.controls = [ft.ProgressRing(width=18, height=18, color=ACCENT),
                           ft.Text("Verificando o ambiente…", color=TXT_FRACO)]
        btn_instalar.visible = False
        btn_avancar.disabled = True
        page.update()

        def concluido(codigo):
            estado["componentes_ok"] = codigo == 0
            if codigo == 0:
                status.controls = [ft.Icon(ft.Icons.CHECK_CIRCLE, color=CORES["CONCLUIDO"], size=20),
                                   ft.Text("Ambiente pronto.", color=TXT)]
                btn_avancar.disabled = False
            else:
                status.controls = [ft.Icon(ft.Icons.WARNING_AMBER, color=CORES["REVISAO_HUMANA"], size=20),
                                   ft.Text("Componentes pendentes.", color=TXT)]
                btn_instalar.visible = True
            page.update()

        _executar([sys.executable, "-m", "notaflow", "doctor"], concluido)

    def _instalar(_=None):
        btn_instalar.disabled = True
        status.controls = [ft.ProgressRing(width=18, height=18, color=ACCENT),
                           ft.Text("Instalando. Autorize a solicitação do Windows, se ela aparecer…", color=TXT)]
        page.update()

        def terminou(_codigo):
            btn_instalar.disabled = False
            _verificar()

        _executar([sys.executable, "-m", "notaflow", "setup"], terminou)

    btn_instalar.on_click = _instalar

    def conteudo_componentes():
        return ft.Column([
            ft.Text("O NotaFlow usa componentes externos (OCR, leitor de PDF e navegador).", color=TXT_FRACO),
            ft.Container(height=4),
            status, btn_instalar,
            ft.Container(saida, bgcolor=BG, border_radius=10, border=ft.Border.all(1, BORDA)),
        ], spacing=10)

    # ---- passo: origem ----
    campo_url = ft.TextField(label="Endereço do portal", value=cfg.portal_url, border_color=BORDA,
                             focused_border_color=ACCENT, visible=cfg.fonte == "portal")
    texto_pasta = ft.Text(cfg.pasta_entrada or "Nenhuma pasta selecionada", color=TXT_FRACO, size=12)
    linha_pasta = ft.Row(
        [ft.Button(content="Selecionar pasta", icon=ft.Icons.FOLDER_OPEN, on_click=None), texto_pasta],
        visible=cfg.fonte == "pasta",
    )
    col_origem = ft.Column(spacing=10)

    async def _selecionar_pasta(_=None):
        caminho = await fp.get_directory_path()
        if caminho:
            cfg.pasta_entrada = caminho
            texto_pasta.value = caminho
            page.update()

    linha_pasta.controls[0].on_click = _selecionar_pasta

    def render_origem():
        def escolher(valor):
            def _h(_=None):
                cfg.fonte = valor
                campo_url.visible = valor == "portal"
                linha_pasta.visible = valor == "pasta"
                render_origem()
                page.update()
            return _h

        col_origem.controls = [
            _opcao_card(ic, tit, desc, cfg.fonte == val, escolher(val)) for val, ic, tit, desc in OPCOES_ORIGEM
        ]

    def conteudo_origem():
        render_origem()
        return ft.Column([col_origem, campo_url, linha_pasta], spacing=12)

    # ---- passo: destino ----
    campo_excel = ft.TextField(label="Arquivo do Excel", value=cfg.excel_path, border_color=BORDA,
                               focused_border_color=ACCENT, visible=cfg.alvo == "excel")
    col_destino = ft.Column(spacing=10)

    def render_destino():
        def escolher(valor):
            def _h(_=None):
                cfg.alvo = valor
                campo_excel.visible = valor == "excel"
                render_destino()
                page.update()
            return _h

        col_destino.controls = [
            _opcao_card(ic, tit, desc, cfg.alvo == val, escolher(val)) for val, ic, tit, desc in OPCOES_DESTINO
        ]

    def conteudo_destino():
        render_destino()
        return ft.Column([col_destino, campo_excel], spacing=12)

    def conteudo_boas_vindas():
        return ft.Column([
            ft.Icon(ft.Icons.AUTO_AWESOME, color=ACCENT, size=46),
            ft.Container(height=4),
            ft.Text("O NotaFlow recebe faturas de fornecedor, lê com OCR, confere os campos e lança no seu "
                    "ERP — do recebimento ao lançamento, sozinho.", size=15, color=TXT),
            ft.Text("Conclua a configuração em três passos para começar a usar.", size=13, color=TXT_FRACO),
        ], spacing=8)

    PASSOS = [
        ("Bem-vindo ao NotaFlow", "Automação do ciclo de lançamento de faturas", conteudo_boas_vindas, "Começar"),
        ("Componentes", "Passo 1 de 3 — pré-requisitos do sistema", conteudo_componentes, "Próximo"),
        ("Origem das faturas", "Passo 2 de 3 — de onde elas vêm", conteudo_origem, "Próximo"),
        ("Destino do lançamento", "Passo 3 de 3 — para qual ERP", conteudo_destino, "Concluir"),
    ]

    def render():
        i = estado["passo"]
        titulo_txt, sub_txt, construir, rotulo = PASSOS[i]
        titulo.value = titulo_txt
        subtitulo.value = "" if reconfig else sub_txt  # reconfig nao mostra "Passo X de 3"
        progresso.visible = not reconfig
        progresso.value = (i + 1) / len(PASSOS)
        btn_voltar.visible = i > inicio
        btn_avancar.content = "Salvar" if (reconfig and i == len(PASSOS) - 1) else rotulo
        miolo.content = ft.Container(construir(), key=str(i))
        btn_avancar.disabled = i == 1 and not estado["componentes_ok"]
        page.update()
        if i == 1:
            _verificar()

    def _avancar(_=None):
        if estado["passo"] >= len(PASSOS) - 1:
            cfg.onboarding_done = True
            settings.salvar(cfg)
            ao_concluir()
            return
        estado["passo"] += 1
        render()

    def _voltar(_=None):
        estado["passo"] = max(inicio, estado["passo"] - 1)
        render()

    btn_avancar.on_click = _avancar
    btn_voltar.on_click = _voltar

    card = _cartao(ft.Column([
        progresso,
        ft.Container(height=6),
        titulo, subtitulo,
        ft.Container(ft.Divider(color=BORDA), padding=ft.Padding(0, 8, 0, 8)),
        ft.Container(miolo, padding=ft.Padding(0, 4, 0, 4)),
        ft.Container(height=4),
        ft.Row([btn_voltar, btn_avancar], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
    ], spacing=6), padding=28)

    layout = ft.Row([ft.Container(card, width=680)], alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.START)
    tela = ft.Container(layout, padding=ft.Padding(24, 48, 24, 24))
    _montar(page, tela)
    render()


# ----------------------------------------------------------------- painel de supervisao


def _painel(page: ft.Page, api_url: str, cfg: settings.Config, fp: ft.FilePicker) -> None:
    _garantir_picker(page, fp)
    vivo = {"on": True}
    snapshot = {"v": None}

    aviso = ft.Text("", color=TXT_FRACO, size=13)
    indicador = ft.Row([ft.Text("Conectando…", color=TXT_FRACO, size=13)], tight=True)
    contadores = ft.Row(wrap=True, spacing=8)
    lista = ft.Column(spacing=10)
    vazio = ft.Container(
        ft.Column([
            ft.Icon(ft.Icons.RECEIPT_LONG, color=TXT_FRACO, size=44),
            ft.Text("Nenhuma fatura recebida.", size=16, color=TXT),
            ft.Text("Envie uma fatura pelo botão acima para ver o NotaFlow trabalhar.", color=TXT_FRACO, size=13),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6),
        padding=48, alignment=ft.Alignment.CENTER, visible=False,
    )

    def atualizar(_=None):
        try:
            jobs = requests.get(f"{api_url}/jobs", timeout=5).json()
        except requests.RequestException as e:
            indicador.controls = [ft.Icon(ft.Icons.CLOUD_OFF, color=CORES["REVISAO_HUMANA"], size=18),
                                  ft.Text("Aguardando o serviço…", color=CORES["REVISAO_HUMANA"], size=13)]
            log.warning("API indisponivel: %s", e)
            page.update()
            return
        # so reconstroi a arvore quando algo muda (id/estado/tentativas) — evita repintar a cada 1,5s
        assinatura = tuple((j["id"], j["state"], j["attempts"]) for j in jobs)
        if assinatura == snapshot["v"]:
            return
        snapshot["v"] = assinatura
        por_estado = Counter(j["state"] for j in jobs)  # contadores derivados do proprio /jobs
        em_andamento = sum(n for est, n in por_estado.items() if est in ATIVOS)
        if em_andamento:
            indicador.controls = [ft.ProgressRing(width=16, height=16, color=ACCENT),
                                  ft.Text(f"Processando {em_andamento} fatura(s)…", color=ACCENT,
                                          weight=ft.FontWeight.W_600, size=13)]
        elif sum(por_estado.values()):
            indicador.controls = [ft.Icon(ft.Icons.CHECK_CIRCLE, color=CORES["CONCLUIDO"], size=18),
                                  ft.Text("Em dia", color=CORES["CONCLUIDO"], weight=ft.FontWeight.W_600, size=13)]
        else:
            indicador.controls = [ft.Text("Aguardando faturas", color=TXT_FRACO, size=13)]
        contadores.controls = [_chip(est, n) for est, n in sorted(por_estado.items())]
        lista.controls = [_job_card(j, api_url, atualizar) for j in jobs]
        vazio.visible = not jobs
        page.update()

    def _enviar_fatura(_=None):
        async def escolher():
            arquivos = await fp.pick_files(allow_multiple=False,
                                           allowed_extensions=["pdf", "png", "jpg", "jpeg"], with_data=True)
            if not arquivos:
                return
            escolhido = arquivos[0]
            nome = Path(escolhido.path).name if escolhido.path else "fatura.pdf"
            conteudo = escolhido.bytes if escolhido.bytes is not None else Path(escolhido.path).read_bytes()

            def envia():
                try:
                    r = requests.post(f"{api_url}/jobs",
                                      files={"arquivo": (nome, conteudo, "application/octet-stream")},
                                      data={"target": cfg.alvo}, timeout=30)
                    aviso.value = _mensagem_envio(r.status_code, nome)
                except requests.RequestException as ex:
                    log.warning("envio falhou: %s", ex)
                    aviso.value = "Não foi possível enviar a fatura. Verifique se o serviço está ativo."
                page.update()
                atualizar()

            threading.Thread(target=envia, daemon=True).start()

        page.run_task(escolher)

    def _coletar_portal(_=None):
        def vai():
            try:
                requests.post(f"{api_url}/jobs", data={"source": "portal"}, timeout=10)
                aviso.value = "Coleta do portal iniciada."
            except requests.RequestException as ex:
                log.warning("coleta falhou: %s", ex)
                aviso.value = "Não foi possível iniciar a coleta. Verifique se o serviço está ativo."
            page.update()
            atualizar()

        threading.Thread(target=vai, daemon=True).start()

    def _importar_pasta(_=None):
        pasta = Path(cfg.pasta_entrada) if cfg.pasta_entrada else None
        if not pasta or not pasta.is_dir():
            aviso.value = "Selecione a pasta em Configurações."
            page.update()
            return

        def vai():
            enviados = 0
            for pdf in sorted(pasta.glob("*.pdf")):
                try:
                    with open(pdf, "rb") as f:
                        requests.post(f"{api_url}/jobs",
                                      files={"arquivo": (pdf.name, f, "application/octet-stream")},
                                      data={"target": cfg.alvo}, timeout=30)
                    enviados += 1
                except requests.RequestException:
                    pass
            aviso.value = f"{enviados} arquivo(s) enviado(s) da pasta."
            page.update()
            atualizar()

        threading.Thread(target=vai, daemon=True).start()

    def _reconfigurar(_=None):
        vivo["on"] = False
        _assistente(page, api_url, cfg, fp, lambda: _painel(page, api_url, cfg, fp), reconfig=True)

    acoes = [_botao_primario("Enviar fatura", _enviar_fatura, icone=ft.Icons.UPLOAD_FILE)]
    if cfg.fonte == "portal":
        acoes.append(ft.Button(content="Coletar do portal", icon=ft.Icons.CLOUD_DOWNLOAD, on_click=_coletar_portal))
    if cfg.fonte == "pasta":
        acoes.append(ft.Button(content="Importar da pasta", icon=ft.Icons.FOLDER_OPEN, on_click=_importar_pasta))

    cabecalho = ft.Row([
        ft.Row([ft.Icon(ft.Icons.RECEIPT_LONG, color=ACCENT, size=26),
                ft.Text("NotaFlow", size=22, weight=ft.FontWeight.BOLD, color=TXT)], spacing=10),
        ft.Container(indicador, padding=ft.Padding(14, 8, 14, 8), border_radius=20, bgcolor=SURFACE,
                     border=ft.Border.all(1, BORDA)),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    barra_acoes = ft.Row([
        ft.Row(acoes, spacing=10),
        ft.Row([ft.Text(f"Origem: {ROTULO_ORIGEM.get(cfg.fonte)}  ·  Destino: {ROTULO_DESTINO.get(cfg.alvo)}",
                        color=TXT_FRACO, size=12),
                ft.TextButton(content="Configurações", icon=ft.Icons.SETTINGS, on_click=_reconfigurar)], spacing=6),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    tela = ft.Container(
        ft.Column([cabecalho, ft.Container(height=4), barra_acoes, aviso, contadores,
                   ft.Container(height=4), lista, vazio], spacing=12),
        padding=ft.Padding(28, 24, 28, 24),
    )
    _montar(page, tela)

    def laco():
        while vivo["on"]:
            atualizar()
            time.sleep(1.5)

    threading.Thread(target=laco, daemon=True).start()


def _mensagem_envio(codigo: int, nome: str) -> str:
    if codigo == 201:
        return f"Fatura enviada: {nome}"
    if codigo == 409:
        return "Fatura já registrada anteriormente (duplicada)."
    if codigo == 400:
        return "Formato não suportado. Envie PDF, PNG ou JPG."
    if codigo == 413:
        return "Arquivo acima do limite permitido."
    return f"Falha no envio (código {codigo})."


def _job_card(job: dict, api_url: str, atualizar) -> ft.Container:
    estado = job["state"]
    cor = CORES.get(estado, ACCENT)
    payload = job.get("payload") or {}

    def acao(caminho: str):
        def vai():
            try:
                requests.post(f"{api_url}/jobs/{job['id']}/{caminho}", timeout=5)
            except requests.RequestException as e:
                log.warning("acao %s falhou: %s", caminho, e)
            atualizar()

        threading.Thread(target=vai, daemon=True).start()

    if estado == "FALHOU":
        botao = ft.Button(content="Reprocessar", icon=ft.Icons.REFRESH, on_click=lambda _: acao("retry"))
    elif estado == "REVISAO_HUMANA":
        botao = _botao_primario("Aprovar", lambda _: acao("aprovar"), icone=ft.Icons.CHECK)
    else:
        botao = ft.Container(width=1)

    if estado in ATIVOS:
        selo = ft.Row([ft.ProgressRing(width=13, height=13, color=cor),
                       ft.Text(estado.replace("_", " ").title(), color=cor, size=12, weight=ft.FontWeight.W_600)],
                      spacing=6, tight=True)
    else:
        selo = ft.Row([ft.Container(width=8, height=8, border_radius=4, bgcolor=cor),
                       ft.Text(estado.replace("_", " ").title(), color=cor, size=12, weight=ft.FontWeight.W_600)],
                      spacing=6, tight=True)

    card = ft.Container(
        content=ft.Row([
            ft.Container(width=4, height=38, border_radius=2, bgcolor=cor),
            ft.Column([ft.Text(str(payload.get("fornecedor") or "—"), color=TXT, weight=ft.FontWeight.W_500),
                       ft.Text(f"#{job['id'][:8]}", color=TXT_FRACO, size=11)], spacing=1, expand=True),
            ft.Text(_total(payload.get("total")), color=TXT, size=14, width=130),
            ft.Container(selo, width=190),
            ft.Container(botao, width=140, alignment=ft.Alignment.CENTER_RIGHT),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
        padding=ft.Padding(14, 12, 14, 12), border_radius=12, bgcolor=SURFACE,
        border=ft.Border.all(1, BORDA), animate_scale=ft.Animation(120, ft.AnimationCurve.EASE_OUT),
    )

    def hover(e):
        card.bgcolor = SURFACE_2 if e.data == "true" else SURFACE
        card.update()

    card.on_hover = hover
    return card
