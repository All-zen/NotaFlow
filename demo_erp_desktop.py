"""ERP fake (Tkinter -> CSV) pra servir de alvo ao bot PyAutoGUI. Rode solto: python demo_erp_desktop.py"""

from __future__ import annotations

import csv
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from notaflow.core.sanitize import neutralizar_formula

TITULO = "ERP Lancamento - NotaFlow Demo"
CSV_SAIDA = Path("lancamentos_desktop.csv")
CAMPOS = ("Fornecedor", "CNPJ", "Data emissao", "Total")


class ErpFake:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(TITULO)
        root.geometry("420x260")
        root.resizable(False, False)

        self.entradas: list[ttk.Entry] = []
        for i, rotulo in enumerate(CAMPOS):
            ttk.Label(root, text=rotulo).grid(row=i, column=0, padx=12, pady=8, sticky="w")
            entrada = ttk.Entry(root, width=36)
            entrada.grid(row=i, column=1, padx=12, pady=8)
            self.entradas.append(entrada)

        salvar = ttk.Button(root, text="Salvar", command=self.salvar)
        salvar.grid(row=len(CAMPOS), column=1, sticky="e", padx=12, pady=12)
        self.status = ttk.Label(root, text=f"Grava em {CSV_SAIDA.name}", foreground="gray")
        self.status.grid(row=len(CAMPOS) + 1, column=0, columnspan=2, pady=4)
        self.entradas[0].focus_set()

    def salvar(self) -> None:
        valores = [e.get() for e in self.entradas]
        # campos digitados vem de dados de fatura -> neutraliza formula injection no CSV
        seguros = [neutralizar_formula(v) for v in valores]
        novo = not CSV_SAIDA.exists()
        with open(CSV_SAIDA, "a", newline="", encoding="utf-8") as f:
            escritor = csv.writer(f)
            if novo:
                escritor.writerow([*CAMPOS, "Lancado em"])
            escritor.writerow([*seguros, datetime.now().isoformat(timespec="seconds")])
        for entrada in self.entradas:
            entrada.delete(0, tk.END)
        self.entradas[0].focus_set()
        self.status.config(text=f"Salvo: {valores[0]}", foreground="green")


def main() -> None:
    root = tk.Tk()
    ErpFake(root)
    root.mainloop()


if __name__ == "__main__":
    main()
