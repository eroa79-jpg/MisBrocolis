"""Generación y lectura real de archivos (DOCX, XLSX, PDF, CSV, MD) con validación de integridad."""
import base64
import csv
import hashlib
import io
import zipfile

from cryptography.fernet import Fernet

from .config import get_settings

MAX_BYTES = 15 * 1024 * 1024
ALLOWED = {"txt", "md", "csv", "json", "docx", "xlsx", "pdf", "pptx"}
MIME = {"txt": "text/plain", "md": "text/markdown", "csv": "text/csv", "json": "application/json",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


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
    if ext in ("docx", "xlsx", "pptx"):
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
    if ext == "pptx":
        from pptx import Presentation
        pr = Presentation(io.BytesIO(data))
        return "\f".join("\n".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame) for sl in pr.slides)
    if ext == "pdf":
        import pypdf
        return "\f".join((p.extract_text() or "") for p in pypdf.PdfReader(io.BytesIO(data)).pages)
    return ""


def build(fmt: str, title: str, body: str, rows: list[list] | None = None, letterhead: dict | None = None) -> bytes:
    """Genera el archivo y lo reabre para validar su integridad antes de entregarlo.
    letterhead: {"org","subtitle","footer","logo_b64","signer_name","signer_role"} (todo opcional)."""
    lh = letterhead or {}
    logo = None
    if lh.get("logo_b64"):
        try:
            logo = base64.b64decode(lh["logo_b64"], validate=True)
        except Exception:
            raise ValueError("Logo inválido (base64)")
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
        sec = d.sections[0]
        if logo:
            sec.header.paragraphs[0].add_run().add_picture(io.BytesIO(logo), width=docx.shared.Inches(1.2))
        if lh.get("org"):
            sec.header.add_paragraph(lh["org"] + (" — " + lh["subtitle"] if lh.get("subtitle") else ""))
        sec.footer.paragraphs[0].text = lh.get("footer", "Documento confidencial")
        d.add_heading(title, 0)
        for para in body.split("\n"):
            d.add_paragraph(para)
        if rows:
            t = d.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Table Grid"
            for i, r in enumerate(rows):
                for j, c in enumerate(r):
                    t.cell(i, j).text = str(c)
        if lh.get("signer_name"):
            d.add_paragraph("\n\n______________________________\n" + lh["signer_name"] + ("\n" + lh["signer_role"] if lh.get("signer_role") else ""))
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
        from reportlab.platypus import Image
        st = getSampleStyleSheet()
        b = io.BytesIO()
        story = []
        if logo:
            story.append(Image(io.BytesIO(logo), width=90, height=45, kind="proportional"))
        if lh.get("org"):
            story.append(Paragraph(escape(lh["org"] + (" — " + lh["subtitle"] if lh.get("subtitle") else "")), st["Heading3"]))
        story += [Paragraph(escape(title), st["Title"]), Spacer(1, 12)] + [Paragraph(escape(p) or "&nbsp;", st["BodyText"]) for p in body.split("\n")]
        if lh.get("signer_name"):
            story += [Spacer(1, 48), Paragraph("______________________________", st["BodyText"]), Paragraph(escape(lh["signer_name"]), st["BodyText"]),
                      Paragraph(escape(lh.get("signer_role", "")), st["BodyText"])]
        foot = lh.get("footer", "Documento confidencial")

        def _footer(canvas, doc):
            canvas.saveState(); canvas.setFont("Helvetica", 8)
            canvas.drawString(40, 25, foot + f" · pág. {doc.page}"); canvas.restoreState()
        SimpleDocTemplate(b, pagesize=A4, title=title).build(story, onFirstPage=_footer, onLaterPages=_footer)
        out = b.getvalue()
    elif fmt == "pptx":
        from pptx import Presentation
        pr = Presentation()
        s0 = pr.slides.add_slide(pr.slide_layouts[0])
        s0.shapes.title.text = title
        s0.placeholders[1].text = lh.get("org", "")
        for block in [x for x in body.split("\n\n") if x.strip()]:
            lines = block.strip().split("\n")
            sl = pr.slides.add_slide(pr.slide_layouts[1])
            sl.shapes.title.text = lines[0][:90]
            sl.placeholders[1].text = "\n".join(lines[1:]) if len(lines) > 1 else ""
        b = io.BytesIO(); pr.save(b); out = b.getvalue()
    else:
        raise ValueError("Formato no soportado: " + fmt)
    if fmt in ("docx", "xlsx", "pdf", "pptx"):
        assert extract_text(fmt, out) is not None  # validación: debe poder reabrirse
        if fmt == "pdf" and not out.startswith(b"%PDF"):
            raise ValueError("PDF inválido")
    return out
