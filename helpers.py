"""Utilitários de teste: PDF mínimo com texto (sem dependências) e pacote ZIP ALUPAR/ACE sintético."""

import io
import zipfile
from typing import Dict, Iterable, List, Tuple


def pdf_com_texto(linhas: Iterable[str]) -> bytes:
    """Gera um PDF de 1 página com o texto, uma linha por linha (Helvetica, WinAnsi)."""
    def esc(s: str) -> bytes:
        return s.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    fluxo = b"BT /F1 10 Tf 12 TL 40 800 Td\n"
    for linha in linhas:
        fluxo += b"(" + esc(linha) + b") Tj T*\n"
    fluxo += b"ET"

    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    saida = io.BytesIO()
    saida.write(b"%PDF-1.4\n")
    offsets = []
    for i, corpo in enumerate(objs, start=1):
        offsets.append(saida.tell())
        saida.write(b"%d 0 obj\n" % i + corpo + b"\nendobj\n")
    xref = saida.tell()
    saida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        saida.write(b"%010d 00000 n \n" % off)
    saida.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref))
    return saida.getvalue()


def zip_de(arquivos: Dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for caminho, conteudo in arquivos.items():
            zf.writestr(caminho, conteudo)
    return buf.getvalue()
