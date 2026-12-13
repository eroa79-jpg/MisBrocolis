import base64
import io
import zipfile
from datetime import date, timedelta

from test_modules import ent, level

def _png():
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (40, 20), (20, 60, 160)).save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


ONE_PX = _png()


def d(n):
    return (date.today() + timedelta(days=n)).isoformat()


def test_units_and_coefficient_warning(client, h):
    e = ent(client, h); level(client, h)
    client.post("/api/units", json={"entity_id": e, "name": "Apto 101", "owner_name": "A", "coefficient": 60}, headers=h)
    assert client.post("/api/units", json={"entity_id": e, "name": "Apto 101", "coefficient": 1}, headers=h).status_code == 409
    assert client.post("/api/units", json={"entity_id": e, "name": "X", "coefficient": 0}, headers=h).status_code == 422
    r = client.get(f"/api/units?entity_id={e}", headers=h).json()
    assert r["total_coefficient"] == 60 and "no 100" in r["warning"]
    client.post("/api/units", json={"entity_id": e, "name": "Apto 102", "coefficient": 40}, headers=h)
    assert client.get(f"/api/units?entity_id={e}", headers=h).json()["warning"] is None


def test_receivables_aging_payments_and_automation(client, h):
    e = ent(client, h); level(client, h)
    mk = lambda debtor, amt, days: client.post("/api/receivables", json={"entity_id": e, "debtor": debtor, "amount": amt, "due_date": d(-days)}, headers=h).json()["id"]
    a, b, c, f = mk("Al día", 100, -5), mk("Mora 20", 200, 20), mk("Mora 100", 1000, 100), mk("Mora 45", 300, 45)
    g = client.get("/api/receivables/aging", headers=h).json()
    assert g["buckets"]["al_dia"]["balance"] == 100 and g["buckets"]["1-30"]["balance"] == 200
    assert g["buckets"]["31-60"]["balance"] == 300 and g["buckets"]["mas_de_90"]["balance"] == 1000
    assert g["total_balance"] == 1600 and g["overdue_balance"] == 1500
    assert client.post(f"/api/receivables/{c}/payments", json={"amount": 2000}, headers=h).status_code == 422
    assert client.post(f"/api/receivables/{c}/payments", json={"amount": 1000}, headers=h).json()["balance"] == 0
    assert client.get("/api/receivables/aging", headers=h).json()["buckets"]["mas_de_90"]["count"] == 0
    mk("Mora 130", 500, 130)
    aid = client.post("/api/automations", json={"name": "cartera", "kind": "overdue_receivables", "params": {"min_days": 90}}, headers=h).json()["id"]
    assert client.post(f"/api/automations/{aid}/run", headers=h).json()["created"] == 1
    assert client.post(f"/api/automations/{aid}/run", headers=h).json()["created"] == 0
    out = client.post("/api/command", json={"text": "cómo está la cartera"}, headers=h).json()
    assert "mas_de_90" in out["output"] and out["sources"]


def test_meeting_quorum_commitments_and_docs(client, h):
    e = ent(client, h); level(client, h)
    ids = [client.post("/api/units", json={"entity_id": e, "name": n, "coefficient": c}, headers=h).json()["id"] for n, c in (("1", 40), ("2", 35), ("3", 25))]
    m = client.post("/api/meetings", json={"entity_id": e, "kind": "asamblea_ordinaria", "title": "Asamblea 2027", "meeting_date": d(30), "agenda": ["Verificación del quórum", "Estados financieros"]}, headers=h).json()["id"]
    q = client.post(f"/api/meetings/{m}/quorum", json={"unit_ids": ids[:2]}, headers=h).json()
    assert q["pct"] == 75 and q["quorum"] is True
    q2 = client.post(f"/api/meetings/{m}/quorum", json={"unit_ids": [ids[2]], "threshold_pct": 50}, headers=h).json()
    assert q2["pct"] == 25 and q2["quorum"] is False
    assert client.post(f"/api/meetings/{m}/quorum", json={"unit_ids": [999]}, headers=h).status_code == 422
    c = client.post(f"/api/meetings/{m}/commitments", json={"text": "Cotizar póliza", "responsible": "Administrador", "due_date": d(-1), "create_task": True}, headers=h).json()
    assert c["task"].startswith("task:")
    assert client.get("/api/commitments", headers=h).json()[0]["overdue"] is True
    aid = client.post("/api/automations", json={"name": "comp", "kind": "overdue_commitments"}, headers=h).json()["id"]
    assert client.post(f"/api/automations/{aid}/run", headers=h).json()["created"] == 1
    for kind in ("agenda", "acta"):
        for fmt in ("docx", "pdf", "pptx"):
            r = client.get(f"/api/meetings/{m}/document?kind={kind}&format={fmt}", headers=h)
            assert r.status_code == 200 and len(r.content) > 100, (kind, fmt)
    acta = client.get(f"/api/meetings/{m}/document?kind=acta&format=md", headers=h).text
    assert "borrador" in acta.lower() and "Cotizar póliza" in acta
    client.patch(f"/api/commitments/{c['id']}/done", headers=h)
    assert client.get("/api/commitments?status=cumplido", headers=h).json()[0]["id"] == c["id"]


def test_letterhead_signature_and_pptx(client, h):
    import docx
    e = ent(client, h); level(client, h)
    assert client.put(f"/api/entities/{e}/letterhead", json={"logo_b64": "no-es-base64!!"}, headers=h).status_code == 422
    ok = client.put(f"/api/entities/{e}/letterhead", json={"org": "RR SERVIPH S.A.S.", "subtitle": "Administración", "footer": "Confidencial",
                                                          "logo_b64": ONE_PX, "signer_name": "Representante Legal", "signer_role": "Administrador"}, headers=h)
    assert ok.status_code == 200
    body = {"title": "Circular", "body": "Estimados propietarios", "entity_id": e}
    r = client.post("/api/documents/generate", json={**body, "format": "docx", "sign": True}, headers=h)
    doc = docx.Document(io.BytesIO(r.content))
    txt = "\n".join(p.text for p in doc.paragraphs)
    assert "Representante Legal" in txt and "RR SERVIPH" in "\n".join(p.text for p in doc.sections[0].header.paragraphs)
    r2 = client.post("/api/documents/generate", json={**body, "format": "docx"}, headers=h)
    assert "Representante Legal" not in "\n".join(p.text for p in docx.Document(io.BytesIO(r2.content)).paragraphs)  # sin firma si no se pide
    assert client.post("/api/documents/generate", json={**body, "format": "pdf", "sign": True}, headers=h).content.startswith(b"%PDF")
    pp = client.post("/api/documents/generate", json={"title": "Informe", "body": "Resumen\nuno\ndos\n\nRiesgos\nA\nB", "format": "pptx", "entity_id": e, "save": True}, headers=h)
    assert zipfile.is_zipfile(io.BytesIO(pp.content))
    assert "Riesgos" in client.get("/api/documents/search/query?q=Riesgos", headers=h).json()[0]["snippet"]
    e2 = ent(client, h, "Otra")
    assert client.post("/api/documents/generate", json={"title": "x", "body": "y", "format": "docx", "entity_id": e2, "sign": True}, headers=h).status_code == 422


def test_vendors_and_isolation(client, h):
    e = ent(client, h); level(client, h)
    client.post("/api/vendors", json={"entity_id": e, "name": "Aseo SAS", "service": "Aseo", "rating": 4}, headers=h)
    assert client.post("/api/vendors", json={"entity_id": e, "name": "X", "rating": 9}, headers=h).status_code == 422
    assert client.get("/api/vendors", headers=h).json()[0]["name"] == "Aseo SAS"
    level(client, h, 5, "consulta")
    assert client.post("/api/receivables", json={"entity_id": e, "debtor": "x", "amount": 1, "due_date": d(0)}, headers=h).status_code == 403
