"""PDF/imagem -> texto via Tesseract. Import de pdf2image/pytesseract sob demanda pra rodar sem os binarios."""

from __future__ import annotations

import time
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from ..core.logging_setup import get_logger

log = get_logger("ocr")

LANG_PADRAO = "por"
TIMEOUT_OCR_PAGINA = 30  # segundos por pagina: PDF hostil nao trava o worker (Tesseract aborta)
TIMEOUT_POPPLER = 30  # segundos: pdfinfo/pdftoppm nao travam o worker indefinidamente
MAX_PAGINAS = 20  # PDF-bomba: limita o trabalho do poppler antes de rasterizar
MAX_PIXELS = 40_000_000  # fatura real cabe folgado; acima disso e bomba de descompressao
MAX_LADO = 4000  # teto da dimensao no pre-processo: o resize 2x nao vira amplificador de DoS

# bomba de descompressao: faz o Image.open LEVANTAR em vez de so avisar (PIL nao recheca no resize)
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
warnings.simplefilter("error", Image.DecompressionBombWarning)


@dataclass
class TextoExtraido:
    texto: str
    paginas: int
    duracao_ms: int


def preprocessar(img: Image.Image) -> Image.Image:
    cinza = ImageOps.grayscale(img)
    contraste = ImageOps.autocontrast(cinza)
    maior = max(contraste.size)
    if maior * 2 <= MAX_LADO:
        fator = 2.0  # upscale ajuda o OCR em fatura pequena
    elif maior <= MAX_LADO:
        return contraste
    else:
        fator = MAX_LADO / maior  # pagina grande -> downscale, nao vira bitmap gigante
    return contraste.resize((int(contraste.width * fator), int(contraste.height * fator)))


def _paginas(file_path: Path) -> list[Image.Image]:
    if file_path.suffix.lower() == ".pdf":
        from pdf2image import convert_from_path
        from pdf2image.pdf2image import pdfinfo_from_path

        # convert_from_path NAO repassa timeout ao pdfinfo interno (parse do arquivo inteiro);
        # entao guardo esse parse com um pdfinfo proprio antes de rasterizar.
        pdfinfo_from_path(str(file_path), timeout=TIMEOUT_POPPLER)
        return convert_from_path(str(file_path), last_page=MAX_PAGINAS, timeout=TIMEOUT_POPPLER)
    return [Image.open(file_path)]


def extrair_texto(file_path, lang: str = LANG_PADRAO) -> TextoExtraido:
    import pytesseract
    from pdf2image.exceptions import PDFPopplerTimeoutError

    file_path = Path(file_path)
    inicio = time.perf_counter()
    try:
        paginas = _paginas(file_path)
        for p in paginas:
            # paginas vindas do poppler nao passam pelo check de bomba do PIL (frombytes, nao open)
            if p.size[0] * p.size[1] > MAX_PIXELS:
                raise RuntimeError("pagina acima do limite de pixels (possivel bomba de descompressao)")
        partes = [
            pytesseract.image_to_string(preprocessar(p), lang=lang, timeout=TIMEOUT_OCR_PAGINA)
            for p in paginas
        ]
    except pytesseract.TesseractNotFoundError as e:
        raise RuntimeError("Tesseract nao encontrado no PATH. Rode `notaflow doctor`.") from e
    except PDFPopplerTimeoutError as e:
        raise RuntimeError("Poppler estourou o timeout processando o PDF.") from e
    duracao = int((time.perf_counter() - inicio) * 1000)
    log.info("OCR %s: %d pagina(s) em %dms", file_path.name, len(paginas), duracao)
    return TextoExtraido(texto="\n".join(partes), paginas=len(paginas), duracao_ms=duracao)
