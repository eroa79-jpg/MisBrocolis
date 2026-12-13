"""Módulos de propiedad horizontal: unidades, cartera, asambleas/consejos, compromisos y proveedores."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, db as dbm, files
from ..models import Commitment, Entity, Meeting, Receivable, Task, Unit, User, Vendor
from ..permissions import allowed_entity_ids
from .app import _ser, current_user, entity_or_403
from .routes_ext import owned, writer

r = APIRouter(prefix="/api")


# ---------- unidades ----------
class UnitIn(BaseModel):
    entity_id: int
    name: str = Field(min_length=1, max_length=100)
    owner_name: str = ""
    coefficient: float = Field(gt=0, le=100)


@r.post("/units", status_code=201)
def add_unit(b: UnitIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    if db.scalar(select(Unit.id).where(Unit.entity_id == b.entity_id, Unit.name == b.name)):
        raise HTTPException(409, "Ya existe una unidad con ese nombre")
    x = Unit(**b.model_dump()); db.add(x); db.commit()
    audit.log(db, u.id, b.entity_id, "unit.created", {"id": x.id})
    return {"id": x.id}


@r.get("/units")
def list_units(entity_id: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    entity_or_403(db, u, entity_id)
    us = list(db.scalars(select(Unit).where(Unit.entity_id == entity_id).order_by(Unit.name)))
    tot = round(sum(x.coefficient for x in us), 6)
    return {"units": [_ser(x, ["id", "name", "owner_name", "coefficient"]) for x in us], "total_coefficient": tot,
            "warning": None if abs(tot - 100) < 0.01 else f"Los coeficientes suman {tot}, no 100: revise contra el reglamento"}


# ---------- cartera ----------
class RecIn(BaseModel):
    entity_id: int
    debtor: str = Field(min_length=1)
    unit_id: int | None = None
    concept: str = "Administración"
    amount: float = Field(gt=0)
    due_date: date


class PayIn(BaseModel):
    amount: float = Field(gt=0)


@r.post("/receivables", status_code=201)
def add_rec(b: RecIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    if b.unit_id is not None:
        un = db.get(Unit, b.unit_id)
        if not un or un.entity_id != b.entity_id:
            raise HTTPException(422, "Unidad inexistente o de otra entidad")
    x = Receivable(**b.model_dump()); db.add(x); db.commit()
    audit.log(db, u.id, b.entity_id, "receivable.created", {"id": x.id, "amount": b.amount})
    return {"id": x.id}


@r.post("/receivables/{rid}/payments")
def pay(rid: int, b: PayIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    """Registra un pago recibido (solo anotación contable interna; no mueve dinero)."""
    x = owned(db, u, Receivable, rid)
    writer(db, u, x.entity_id)
    if b.amount > x.amount - x.paid + 0.005:
        raise HTTPException(422, "El pago excede el saldo")
    x.paid += b.amount; db.commit()
    audit.log(db, u.id, x.entity_id, "receivable.payment", {"id": rid, "amount": b.amount})
    return {"balance": round(x.amount - x.paid, 2)}


BUCKETS = [("al_dia", None, 0), ("1-30", 1, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("mas_de_90", 91, None)]


def aging(db: Session, u: User, entity_id: int | None = None, today: date | None = None):
    today = today or date.today()
    ids = allowed_entity_ids(db, u)
    q = select(Receivable).where(Receivable.entity_id.in_(ids))
    if entity_id is not None:
        q = q.where(Receivable.entity_id == entity_id)
    out = {k: {"count": 0, "balance": 0.0} for k, *_ in BUCKETS}
    detail = []
    for x in db.scalars(q):
        bal = x.amount - x.paid
        if bal <= 0.005:
            continue
        days = (today - x.due_date).days
        key = "al_dia" if days <= 0 else "1-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "mas_de_90"
        out[key]["count"] += 1; out[key]["balance"] += bal
        detail.append({"id": x.id, "entity_id": x.entity_id, "debtor": x.debtor, "concept": x.concept, "balance": round(bal, 2),
                       "days_overdue": max(days, 0), "bucket": key})
    for v in out.values():
        v["balance"] = round(v["balance"], 2)
    total = round(sum(v["balance"] for v in out.values()), 2)
    overdue = round(total - out["al_dia"]["balance"], 2)
    return {"as_of": today.isoformat(), "buckets": out, "total_balance": total, "overdue_balance": overdue,
            "detail": sorted(detail, key=lambda d: -d["days_overdue"]),
            "note": "Basado en los registros cargados; no reemplaza el estado de cuenta contable. Intereses de mora no calculados."}


@r.get("/receivables/aging")
def aging_ep(entity_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if entity_id is not None:
        entity_or_403(db, u, entity_id)
    return aging(db, u, entity_id)


# ---------- asambleas y consejos ----------
class MeetingIn(BaseModel):
    entity_id: int
    kind: str = Field(pattern="^(asamblea_ordinaria|asamblea_extraordinaria|consejo|comite)$")
    title: str
    meeting_date: date | None = None
    agenda: list[str] = []


@r.post("/meetings", status_code=201)
def add_meeting(b: MeetingIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    m = Meeting(**b.model_dump()); db.add(m); db.commit()
    audit.log(db, u.id, b.entity_id, "meeting.created", {"id": m.id})
    return {"id": m.id}


@r.get("/meetings")
def list_meetings(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    return [_ser(m, ["id", "entity_id", "kind", "title", "meeting_date", "status", "agenda"]) for m in
            db.scalars(select(Meeting).where(Meeting.entity_id.in_(ids)).order_by(Meeting.meeting_date))]


class AttendIn(BaseModel):
    unit_ids: list[int]
    threshold_pct: float = Field(50.0, gt=0, le=100)  # umbral que usted fija según Ley 675/reglamento


@r.post("/meetings/{mid}/quorum")
def quorum(mid: int, b: AttendIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    """Suma coeficientes de las unidades presentes. El umbral lo define el usuario (se debe verificar en la Ley 675 y el reglamento)."""
    m = owned(db, u, Meeting, mid)
    writer(db, u, m.entity_id)
    units = list(db.scalars(select(Unit).where(Unit.entity_id == m.entity_id)))
    by_id = {x.id: x for x in units}
    bad = [i for i in b.unit_ids if i not in by_id]
    if bad:
        raise HTTPException(422, f"Unidades que no pertenecen a la entidad: {bad}")
    ids = sorted(set(b.unit_ids))
    present = round(sum(by_id[i].coefficient for i in ids), 6)
    total = round(sum(x.coefficient for x in units), 6)
    pct = round(present / total * 100, 4) if total else 0.0
    m.attendees = ids; db.commit()
    audit.log(db, u.id, m.entity_id, "meeting.quorum", {"id": mid, "pct": pct, "threshold": b.threshold_pct})
    return {"present_units": len(ids), "present_coefficient": present, "total_coefficient": total, "pct": pct,
            "threshold_pct": b.threshold_pct, "quorum": pct > b.threshold_pct,
            "note": "El umbral es el que usted indicó. Verifique el quórum y las mayorías exigidas en la Ley 675 de 2001 y el reglamento de la copropiedad."}


class CommIn(BaseModel):
    text: str = Field(min_length=3)
    responsible: str = ""
    due_date: date | None = None
    create_task: bool = False


@r.post("/meetings/{mid}/commitments", status_code=201)
def add_commitment(mid: int, b: CommIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    m = owned(db, u, Meeting, mid)
    writer(db, u, m.entity_id)
    c = Commitment(meeting_id=mid, entity_id=m.entity_id, text=b.text, responsible=b.responsible, due_date=b.due_date)
    db.add(c)
    ref = None
    if b.create_task:
        t = Task(entity_id=m.entity_id, title=f"[{m.title}] {b.text}"[:500], priority="media", due_date=b.due_date, created_by=u.id, source="acta")
        db.add(t); db.flush(); ref = f"task:{t.id}"
    db.commit()
    audit.log(db, u.id, m.entity_id, "commitment.created", {"id": c.id, "task": ref})
    return {"id": c.id, "task": ref}


@r.get("/commitments")
def list_commitments(status: str | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    q = select(Commitment).where(Commitment.entity_id.in_(ids))
    if status:
        q = q.where(Commitment.status == status)
    today = date.today()
    return [{**_ser(c, ["id", "meeting_id", "entity_id", "text", "responsible", "due_date", "status"]),
             "overdue": bool(c.status == "pendiente" and c.due_date and c.due_date < today)} for c in db.scalars(q)]


@r.patch("/commitments/{cid}/done")
def done(cid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    c = owned(db, u, Commitment, cid)
    writer(db, u, c.entity_id)
    c.status = "cumplido"; db.commit()
    audit.log(db, u.id, c.entity_id, "commitment.done", {"id": cid})
    return {"ok": True}


def _meeting_text(db, m: Meeting, kind: str) -> tuple[str, str]:
    ent = db.get(Entity, m.entity_id)
    fecha = m.meeting_date.isoformat() if m.meeting_date else "fecha por definir"
    if kind == "agenda":
        body = f"{ent.name}\n{m.title} — {fecha}\n\nORDEN DEL DÍA\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(m.agenda, 1)) if m.agenda else f"{ent.name}\n{m.title} — {fecha}\n\n(Sin puntos en el orden del día)"
        return f"Orden del día — {m.title}", body
    cs = list(db.scalars(select(Commitment).where(Commitment.meeting_id == m.id)))
    body = (f"{ent.name}\nBORRADOR DE ACTA — {m.title} — {fecha}\n\nEstado: borrador generado por JARVIS; debe ser revisado, completado y aprobado por el secretario y el presidente.\n\n"
            f"Asistencia registrada: {len(m.attendees)} unidades.\n\nORDEN DEL DÍA TRATADO\n" + ("\n".join(f"{i}. {a}" for i, a in enumerate(m.agenda, 1)) or "(sin puntos)") +
            "\n\nDECISIONES Y COMPROMISOS\n" + ("\n".join(f"- {c.text} (responsable: {c.responsible or 'por definir'}; plazo: {c.due_date or 'sin plazo'})" for c in cs) or "(ninguno registrado)") +
            "\n\n[Las deliberaciones y votaciones deben transcribirse de los soportes de la reunión; este borrador no las inventa.]")
    return f"Acta (borrador) — {m.title}", body


@r.get("/meetings/{mid}/document")
def meeting_doc(mid: int, kind: str = "agenda", format: str = "docx", u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if kind not in ("agenda", "acta") or format not in ("docx", "pdf", "pptx", "md"):
        raise HTTPException(422, "kind: agenda|acta; format: docx|pdf|pptx|md")
    m = owned(db, u, Meeting, mid)
    title, body = _meeting_text(db, m, kind)
    lh = dict((db.get(Entity, m.entity_id).meta or {}).get("letterhead") or {})
    lh.pop("signer_name", None); lh.pop("signer_role", None)  # las actas no se firman automáticamente
    data = files.build(format, title, body, None, lh)
    audit.log(db, u.id, m.entity_id, "meeting.document", {"id": mid, "kind": kind, "format": format})
    return Response(data, media_type=files.MIME[format], headers={"Content-Disposition": f'attachment; filename="{kind}.{format}"'})


# ---------- proveedores ----------
class VendorIn(BaseModel):
    entity_id: int
    name: str = Field(min_length=2)
    tax_id: str = ""
    service: str = ""
    rating: int | None = Field(None, ge=1, le=5)
    notes: str = ""


@r.post("/vendors", status_code=201)
def add_vendor(b: VendorIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    v = Vendor(**b.model_dump()); db.add(v); db.commit()
    audit.log(db, u.id, b.entity_id, "vendor.created", {"id": v.id})
    return {"id": v.id}


@r.get("/vendors")
def list_vendors(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    return [_ser(v, ["id", "entity_id", "name", "tax_id", "service", "rating", "notes"]) for v in db.scalars(select(Vendor).where(Vendor.entity_id.in_(ids)))]
