import io
from datetime import date, timedelta

from test_modules import ent, level
from jarvis.api.routes_legal import add_business_days


def d(n):
    return (date.today() + timedelta(days=n)).isoformat()


def test_business_days_skip_weekends():
    assert add_business_days(date(2026, 12, 4), 1) == date(2026, 12, 7)   # viernes -> lunes
    assert add_business_days(date(2026, 12, 4), 5) == date(2026, 12, 11)
    assert add_business_days(date(2026, 12, 7), 0) == date(2026, 12, 7)


def test_pqrs_requires_user_defined_term_and_tracks_deadline(client, h):
    e = ent(client, h); level(client, h)
    base = {"entity_id": e, "kind": "peticion", "requester": "Propietario Apto 101", "subject": "Solicitud de copia del contrato"}
    assert client.post("/api/pqrs", json=base, headers=h).status_code == 422   # sin plazo no asume nada
    assert client.post("/api/pqrs", json={**base, "due_date": d(-3), "received_date": d(-1)}, headers=h).status_code == 422
    ok = client.post("/api/pqrs", json={**base, "term_days": 10, "term_type": "calendario"}, headers=h).json()
    assert ok["due_date"] == d(10)
    hab = client.post("/api/pqrs", json={**base, "term_days": 3, "term_type": "habiles"}, headers=h).json()
    assert "festivos" in hab["note"]
    late = client.post("/api/pqrs", json={**base, "subject": "Vencida", "received_date": d(-20), "due_date": d(-2)}, headers=h).json()
    lst = {x["id"]: x for x in client.get("/api/pqrs", headers=h).json()}
    assert lst[late["id"]]["overdue"] is True and lst[ok["id"]]["days_left"] == 10
    assert client.post(f"/api/pqrs/{late['id']}/respond", json={"response_text": "Respondida con soportes"}, headers=h).json()["on_time"] is False
    assert client.get("/api/pqrs?status=respondida", headers=h).json()[0]["overdue"] is False


def test_pqrs_draft_has_disclaimer_and_no_signature(client, h):
    import docx
    e = ent(client, h); level(client, h)
    client.put(f"/api/entities/{e}/letterhead", json={"org": "RR SERVIPH S.A.S.", "signer_name": "Rep Legal", "signer_role": "Administrador"}, headers=h)
    pid = client.post("/api/pqrs", json={"entity_id": e, "kind": "queja", "requester": "X", "subject": "Ruido en zonas comunes", "term_days": 5, "term_type": "calendario"}, headers=h).json()["id"]
    md = client.get(f"/api/pqrs/{pid}/draft?format=md", headers=h).text
    assert "No constituye asesoría jurídica" in md and "[COMPLETAR" in md
    dx = client.get(f"/api/pqrs/{pid}/draft?format=docx", headers=h)
    txt = "\n".join(p.text for p in docx.Document(io.BytesIO(dx.content)).paragraphs)
    assert "Rep Legal" not in txt
    assert client.get(f"/api/pqrs/{pid}/draft?format=exe", headers=h).status_code == 422


def test_legal_matters_deadlines_automation_and_command(client, h):
    e = ent(client, h); level(client, h)
    m = client.post("/api/legal", json={"entity_id": e, "kind": "tutela", "title": "Tutela contra la administración", "reference": "2026-0001", "next_deadline": d(2), "deadline_note": "Contestar"}, headers=h).json()["id"]
    client.post("/api/legal", json={"entity_id": e, "kind": "cobro_juridico", "title": "Cobro lejano", "next_deadline": d(60)}, headers=h)
    assert client.post("/api/legal", json={"entity_id": e, "kind": "inventado", "title": "xx"}, headers=h).status_code == 422
    dl = client.get("/api/legal/deadlines", headers=h).json()
    assert [i["ref"] for i in dl] == [f"legal:{m}"]
    aid = client.post("/api/automations", json={"name": "plazos", "kind": "legal_deadlines"}, headers=h).json()["id"]
    assert client.post(f"/api/automations/{aid}/run", headers=h).json()["created"] == 1
    assert client.post(f"/api/automations/{aid}/run", headers=h).json()["created"] == 0
    al = client.get("/api/alerts", headers=h).json()[0]
    assert al["severity"] == "critica" and "tutela" in al["title"].lower()
    out = client.post("/api/command", json={"text": "¿qué plazos tengo de tutelas y derechos de petición?"}, headers=h).json()
    assert "tutela" in out["output"].lower() and "asesoría jurídica" in out["output"] and out["sources"]
    client.patch(f"/api/legal/{m}", json={"status": "cerrado"}, headers=h)
    assert client.get("/api/legal/deadlines", headers=h).json() == []


def test_legal_isolation_and_readonly(client, h):
    e = ent(client, h); level(client, h, 5, "auditor")
    assert client.post("/api/pqrs", json={"entity_id": e, "kind": "queja", "requester": "x", "subject": "abc", "term_days": 5}, headers=h).status_code == 403
    assert client.post("/api/legal", json={"entity_id": e, "kind": "otro", "title": "abc"}, headers=h).status_code == 403
