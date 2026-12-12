"""Generación y lectura real de archivos (DOCX, XLSX, PDF, CSV, MD) con validación de integridad."""
import base64
import csv
import hashlib
import io
import zipfile

from cryptography.fernet import Fernet

from .config import get_settings

MAX_BYTES = 15 * 1024 * 1024
ALLOWED = {"txt", "md", "csv", "json", "docx", "xlsx", "pdf"}
MIME = {"txt": "text/plain", "md": "text/markdown", "csv": "text/csv", "json": "application/json",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}


def _fernet() -> Fernet:
    import os
    key = os.getenv("JARVIS_DATA_KEY")
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(("data:" + get_settings().secret_key).encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt(b: bytes) -> bytes:
    return _fernet().encrypt(b)


def decrypt(b: bytes) -> bytes:
    return _fernet().decrypt(b)


def ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def validate_upload(name: str, data: bytes) -> str:
    """Rechaza extensiones no permitidas, tamaños excesivos y archivos cuyo contenido no coincide con su tipo."""
    ext = ext_of(name)
    if ext not in ALLOWED:
        raise ValueError(f"Tipo no permitido: .{ext}")
    if len(data) > MAX_BYTES or not data:
        raise ValueError("Archivo vacío o mayor a 15 MB")
    if ext == "pdf" and not data.startswith(b"%PDF"):
        raise ValueError("El contenido no es un PDF")
    if ext in ("docx", "xlsx"):
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise ValueError("El contenido no es un archivo Office válido")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
                raise ValueError("Archivo comprimido sospechoso (zip bomb)")
    return ext


def extract_text(ext: str, data: bytes) -> str:
    if ext in ("txt", "md", "csv", "json"):
        return data.decode("utf-8", errors="replace")
    if ext == "docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            parts += [" | ".join(c.text for c in r.cells) for r in t.rows]
        return "\n".join(parts)
    if ext == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return "\n".join(f"[{ws.title}] " + " | ".join("" if c is None else str(c) for c in row)
                         for ws in wb.worksheets for row in ws.iter_rows(values_only=True))
    if ext == "pdf":
        import pypdf
        return "\f".join((p.extract_text() or "") for p in pypdf.PdfReader(io.BytesIO(data)).pages)
    return ""


def build(fmt: str, title: str, body: str, rows: list[list] | None = None) -> bytes:
    """Genera el archivo y lo reabre para validar su integridad antes de entregarlo."""
    if fmt == "md":
        out = f"# {title}\n\n{body}\n".encode()
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        for r in rows or [[title], [body]]:
            w.writerow(r)
        out = buf.getvalue().encode("utf-8-sig")
    elif fmt == "docx":
        import docx
        d = docx.Document()
        d.add_heading(title, 0)
        for para in body.split("\n"):
            d.add_paragraph(para)
        if rows:
            t = d.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Table Grid"
            for i, r in enumerate(rows):
                for j, c in enumerate(r):
                    t.cell(i, j).text = str(c)
        d.add_paragraph("Generado por JARVIS 360° AI — RR SERVIPH S.A.S. Documento confidencial.")
        b = io.BytesIO(); d.save(b); out = b.getvalue()
    elif fmt == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Datos"[:31]
        for r in rows or [[title], [body]]:
            ws.append(list(r))
        b = io.BytesIO(); wb.save(b); out = b.getvalue()
    elif fmt == "pdf":
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        from xml.sax.saxutils import escape
        st = getSampleStyleSheet()
        b = io.BytesIO()
        SimpleDocTemplate(b, pagesize=A4, title=title).build(
            [Paragraph(escape(title), st["Title"]), Spacer(1, 12)] +
            [Paragraph(escape(p) or "&nbsp;", st["BodyText"]) for p in body.split("\n")])
        out = b.getvalue()
    else:
        raise ValueError("Formato no soportado: " + fmt)
    if fmt in ("docx", "xlsx", "pdf"):
        assert extract_text(fmt, out) is not None  # validación: debe poder reabrirse
        if fmt == "pdf" and not out.startswith(b"%PDF"):
            raise ValueError("PDF inválido")
    return out
