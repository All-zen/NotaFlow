"""Gera os PDFs de fatura ficticios da demo. A 05 e copia da 01 (testa idempotencia) e a 04 sai
borrada de proposito pra cair em revisao humana."""

from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


def _fonte(tamanho: int):
    for nome in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    return ImageFont.load_default(size=tamanho)


def _cnpj(base12: str) -> str:
    def dv(parcial: str, pesos: list[int]) -> str:
        resto = sum(int(d) * p for d, p in zip(parcial, pesos, strict=True)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(base12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = dv(base12 + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    n = base12 + d1 + d2
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


def _texto(fornecedor: str, base_cnpj: str, data: str, item: str, item_valor: str, total: str) -> str:
    return (
        f"{fornecedor}\n"
        f"CNPJ: {_cnpj(base_cnpj)}\n"
        f"Rua das Industrias, 100 - Sul do Brasil\n\n"
        f"Data de emissao: {data}\n\n"
        f"Descricao                          Valor\n"
        f"{item:<32} R$ {item_valor}\n"
        f"TOTAL DA NOTA                      R$ {total}\n"
    )


FATURAS = [
    ("fatura_01_energia.pdf", _texto("ENERSUL DISTRIBUIDORA SA", "061981180001", "2026-05-12",
                                     "Energia eletrica - consumo kWh", "612,40", "612,40"), False),
    ("fatura_02_material.pdf", _texto("EMBALAGENS DO SUL LTDA", "112223330001", "2026-05-14",
                                      "Caixas de papelao - material", "1.280,00", "1.280,00"), False),
    ("fatura_03_servico.pdf", _texto("MANUTENCAO PREDIAL ME", "334455660001", "2026-05-15",
                                     "Prestacao de servico de manutencao", "950,00", "950,00"), False),
    ("fatura_04_borrada.pdf", _texto("TELECOM BANDA LARGA SA", "778899000001", "2026-05-16",
                                     "Internet link dedicado", "499,90", "499,90"), True),
]


def _gerar_pdf(texto: str, caminho: Path, borrar: bool) -> None:
    img = Image.new("RGB", (1000, 1400), "white")
    ImageDraw.Draw(img).multiline_text((70, 90), texto, fill="black", font=_fonte(30), spacing=16)
    if borrar:
        img = img.filter(ImageFilter.GaussianBlur(2.4))
    img.save(caminho, "PDF", resolution=120.0)


def gerar_samples(destino: str = "samples") -> list[Path]:
    pasta = Path(destino)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, texto, borrar in FATURAS:
        _gerar_pdf(texto, pasta / nome, borrar)
    shutil.copyfile(pasta / FATURAS[0][0], pasta / "fatura_05_duplicata.pdf")
    return sorted(pasta.glob("*.pdf"))


if __name__ == "__main__":
    arquivos = gerar_samples()
    print(f"{len(arquivos)} samples gerados em samples/")
