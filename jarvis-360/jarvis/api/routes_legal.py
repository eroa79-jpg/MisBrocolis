"""PQRS y asuntos jurídicos: control de plazos y borradores. NO emite conceptos jurídicos ni fija plazos legales:
el plazo de cada caso lo define el usuario (verificar norma vigente) y el sistema solo lo calcula y vigila."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, db as dbm, files
from ..models import Entity, LegalMatter, Pqrs, User
from ..permissions import allowed_entity_ids
from .app import _ser, current_user, entity_or_403
from .routes_ext import owned, writer

r = APIRouter(prefix="/api")
DISCLAIMER = "Borrador automatizado para revisión del administrador y/o abogado. No constituye asesoría jurídica vinculante."


def add_business_days(start: date, n: int) -> date:
    """Suma días hábiles saltando sábados y domingos. NO conoce festivos: verifique el calendario oficial."""
    d, left = start, n
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


class PqrsIn(BaseModel):
    entity_id: int
    kind: str = Field(pattern="^(peticion|queja|reclamo|sugerencia)$")
    requester: str = Field(min_length=1)
    subject: str = Field(min_length=3, max_length=500)
    description: str = ""
    received_date: date | None = None
    term_days: int | None = Field(None, ge=1, le=365)   # plazo definido por el usuario
    term_type: str = Field("habiles", pattern="^(habiles|calendario)$")
    due_date: date | None = None                         # alternativa: fecha límite explícita


@r.post("/pqrs", status_code=201)
def add_pqrs(b: PqrsIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    rec = b.received_date or date.today()
    if b.due_date:
        due, note = b.due_date, None
    elif b.term_days:
        due = add_business_days(rec, b.term_days) if b.term_type == "habiles" else rec + timedelta(days=b.term_days)
        note = "Días hábiles calculados sin festivos (solo sábados y domingos): confirme la fecha." if b.term_type == "habiles" else None
    else:
        raise HTTPException(422, "Indique term_days (plazo) o due_date. El sistema no asume plazos legales: verifique la norma aplicable.")
    if due < rec:
        raise HTTPException(422, "La fecha límite es anterior a la recepción")
    x = Pqrs(entity_id=b.entity_id, kind=b.kind, requester=b.requester, subject=b.subject, description=b.description, received_date=rec, due_date=due)
    db.add(x); db.commit()
    audit.log(db, u.id, b.entity_id, "pqrs.created", {"id": x.id, "due": due.isoformat()})
    return {"id": x.id, "due_date": due.isoformat(), "note": note}


def _pq(x: Pqrs, today: date):
    left = (x.due_date - today).days
    return {**_ser(x, ["id", "entity_id", "kind", "requester", "subject", "received_date", "due_date", "status", "responded_date"]),
            "days_left": None if x.status == "respondida" else left, "overdue": x.status != "respondida" and left < 0}


@r.get("/pqrs")
def list_pqrs(status: str | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    q = select(Pqrs).where(Pqrs.entity_id.in_(ids)).order_by(Pqrs.due_date)
    if status:
        q = q.where(Pqrs.status == status)
    t = date.today()
    return [_pq(x, t) for x in db.scalars(q)]


class RespondIn(BaseModel):
    response_text: str = Field(min_length=3)
    responded_date: date | None = None


@r.post("/pqrs/{pid}/respond")
def respond(pid: int, b: RespondIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    """Registra que se respondió (no envía nada al peticionario)."""
    x = owned(db, u, Pqrs, pid)
    writer(db, u, x.entity_id)
    x.response_text, x.responded_date, x.status = b.response_text, b.responded_date or date.today(), "respondida"
    db.commit()
    audit.log(db, u.id, x.entity_id, "pqrs.responded", {"id": pid, "on_time": x.responded_date <= x.due_date})
    return {"on_time": x.responded_date <= x.due_date}


@r.get("/pqrs/{pid}/draft")
def draft(pid: int, format: str = "docx", u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if format not in ("docx", "pdf", "md"):
        raise HTTPException(422, "Formato: docx, pdf o md")
    x = owned(db, u, Pqrs, pid)
    ent = db.get(Entity, x.entity_id)
    body = (f"{DISCLAIMER}\n\nFecha: [COMPLETAR]\n\nSeñor(a) {x.requester}\n\nAsunto: Respuesta a su {x.kind} — {x.subject}\n\n"
            f"Recibimos su comunicación el {x.received_date.isoformat()}, relacionada con: {x.subject}.\n\n"
            "Antecedentes verificados: [COMPLETAR con hechos y soportes documentales]\n\n"
            "Respuesta de fondo: [COMPLETAR]\n\nFundamento normativo y reglamentario: [COMPLETAR; verificar vigencia de cada norma citada]\n\n"
            f"Cordialmente,\n\n{ent.name}")
    lh = dict((ent.meta or {}).get("letterhead") or {})
    lh.pop("signer_name", None); lh.pop("signer_role", None)  # nunca se firma automáticamente
    data = files.build(format, f"Respuesta — {x.subject}"[:90], body, None, lh)
    audit.log(db, u.id, x.entity_id, "pqrs.draft", {"id": pid, "format": format})
    return Response(data, media_type=files.MIME[format], headers={"Content-Disposition": f'attachment; filename="respuesta_pqrs_{pid}.{format}"'})


# ---------- asuntos jurídicos ----------
class MatterIn(BaseModel):
    entity_id: int
    kind: str = Field(pattern="^(tutela|proceso_judicial|recurso|requerimiento_autoridad|cobro_juridico|otro)$")
    title: str = Field(min_length=3)
    counterparty: str = ""
    reference: str = ""
    next_deadline: date | None = None
    deadline_note: str = ""
    notes: str = ""


@r.post("/legal", status_code=201)
def add_matter(b: MatterIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    m = LegalMatter(**b.model_dump()); db.add(m); db.commit()
    audit.log(db, u.id, b.entity_id, "legal.created", {"id": m.id, "kind": b.kind})
    return {"id": m.id}


@r.get("/legal")
def list_matters(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    t = date.today()
    out = []
    for m in db.scalars(select(LegalMatter).where(LegalMatter.entity_id.in_(ids)).order_by(LegalMatter.next_deadline.is_(None), LegalMatter.next_deadline)):
        left = (m.next_deadline - t).days if m.next_deadline and m.status == "abierto" else None
        out.append({**_ser(m, ["id", "entity_id", "kind", "title", "counterparty", "reference", "next_deadline", "deadline_note", "status", "notes"]),
                    "days_left": left, "overdue": left is not None and left < 0})
    return out


class MatterPatch(BaseModel):
    next_deadline: date | None = None
    deadline_note: str | None = None
    status: str | None = Field(None, pattern="^(abierto|cerrado)$")
    notes: str | None = None


@r.patch("/legal/{mid}")
def patch_matter(mid: int, b: MatterPatch, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    m = owned(db, u, LegalMatter, mid)
    writer(db, u, m.entity_id)
    for k, v in b.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    db.commit()
    audit.log(db, u.id, m.entity_id, "legal.updated", {"id": mid, **b.model_dump(exclude_unset=True, mode="json")})
    return {"ok": True}


def deadlines(db: Session, u: User, horizon_days: int = 7, entity_id: int | None = None):
    """Plazos vencidos y próximos de PQRS y asuntos jurídicos."""
    ids = allowed_entity_ids(db, u)
    if entity_id is not None:
        ids = ids & {entity_id}
    t, lim, items = date.today(), date.today() + timedelta(days=horizon_days), []
    for x in db.scalars(select(Pqrs).where(Pqrs.entity_id.in_(ids), Pqrs.status != "respondida")):
        if x.due_date <= lim:
            items.append({"ref": f"pqrs:{x.id}", "entity_id": x.entity_id, "title": f"{x.kind}: {x.subject}", "due": x.due_date, "days_left": (x.due_date - t).days})
    for m in db.scalars(select(LegalMatter).where(LegalMatter.entity_id.in_(ids), LegalMatter.status == "abierto", LegalMatter.next_deadline.is_not(None))):
        if m.next_deadline <= lim:
            items.append({"ref": f"legal:{m.id}", "entity_id": m.entity_id, "title": f"{m.kind}: {m.title}", "due": m.next_deadline, "days_left": (m.next_deadline - t).days})
    return sorted(items, key=lambda i: i["due"])


@r.get("/legal/deadlines")
def deadlines_ep(horizon_days: int = 7, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    return [{**i, "due": i["due"].isoformat()} for i in deadlines(db, u, horizon_days)]
