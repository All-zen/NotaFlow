"""Portal-alvo fake (Flask): 5 faturas atras de um login demo/demo, servidas de samples/.

Modo caos (?chaos=1, env PORTAL_CHAOS=1 ou chaos=True): delay de loading, popup e um 500 a cada N
requests, pro collector ter retry e popup pra lidar."""

from __future__ import annotations

import os
import random
import time
from pathlib import Path

from flask import Flask, abort, redirect, render_template_string, request, send_file, session, url_for
from werkzeug.utils import secure_filename

CREDENCIAL = ("demo", "demo")

LOGIN_HTML = """<!doctype html><title>Portal Fornecedores</title>
<h2>Portal Fornecedores</h2>
{% if erro %}<p style="color:red">{{ erro }}</p>{% endif %}
<form method="post" action="/login">
  <input name="usuario" id="usuario" placeholder="usuario">
  <input name="senha" id="senha" type="password" placeholder="senha">
  <button id="entrar" type="submit">Entrar</button>
</form>"""

FATURAS_HTML = """<!doctype html><title>Faturas</title>
<h2>Faturas a receber</h2>
{% if popup %}
<div id="modal-pesquisa" style="border:2px solid #444;padding:16px;margin-bottom:16px">
  <p>Pesquisa de satisfacao! Voce recomendaria o portal?</p>
  <button id="fechar-modal" onclick="this.parentElement.remove()">Fechar</button>
</div>
{% endif %}
<table id="faturas" border="1" cellpadding="6">
  <tr><th>#</th><th>Arquivo</th><th>PDF</th></tr>
  {% for nome in pdfs %}
  <tr><td>{{ loop.index }}</td><td>{{ nome }}</td>
      <td><a class="pdf" href="/faturas/{{ nome }}">baixar</a></td></tr>
  {% endfor %}
</table>"""


def criar_portal(samples_dir: str = "samples", chaos: bool | None = None, erro_a_cada: int = 4) -> Flask:
    app = Flask(__name__)
    # demo: fallback fixo; em uso real defina PORTAL_SECRET no ambiente
    app.secret_key = os.environ.get("PORTAL_SECRET", "notaflow-demo")
    pasta = Path(samples_dir).resolve()  # absoluto: send_file (Flask 3) da 500 com path relativo
    estado = {"requests": 0}

    def caos_ligado() -> bool:
        if chaos is not None:
            return chaos
        return os.environ.get("PORTAL_CHAOS") == "1" or request.args.get("chaos") == "1"

    def talvez_caos() -> None:
        if not caos_ligado():
            return
        estado["requests"] += 1
        time.sleep(random.uniform(0.5, 2.0))  # simula loading
        if estado["requests"] % erro_a_cada == 0:
            abort(500)

    @app.get("/login")
    def login_form():
        return render_template_string(LOGIN_HTML)

    @app.post("/login")
    def login():
        if (request.form.get("usuario"), request.form.get("senha")) == CREDENCIAL:
            session["logado"] = True
            return redirect(url_for("faturas"))
        return render_template_string(LOGIN_HTML, erro="credenciais invalidas"), 401

    @app.get("/faturas")
    def faturas():
        if not session.get("logado"):
            return redirect(url_for("login_form"))
        talvez_caos()
        pdfs = sorted(p.name for p in pasta.glob("*.pdf"))[:5]
        return render_template_string(FATURAS_HTML, pdfs=pdfs, popup=caos_ligado())

    @app.get("/faturas/<nome>")
    def baixar(nome: str):
        seguro = secure_filename(nome)
        arquivo = pasta / seguro
        if not seguro.lower().endswith(".pdf") or not arquivo.is_file():
            abort(404)
        return send_file(arquivo, mimetype="application/pdf")

    return app
