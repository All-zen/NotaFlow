from PIL import Image

from notaflow.ocr.extract import preprocessar

# So o pre-processamento (PIL puro) entra no CI. O OCR fim-a-fim depende de Tesseract/Poppler
# instalados e roda na demo, nao no CI.


def test_preprocessar_converte_para_cinza_e_dobra():
    original = Image.new("RGB", (40, 30), (120, 60, 200))
    saida = preprocessar(original)
    assert saida.mode == "L"
    assert saida.size == (80, 60)
