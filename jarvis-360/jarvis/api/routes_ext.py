"""Módulos de Fases 2-4 que no requieren credenciales externas."""
import hashlib
import re
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, automation, db as dbm, files, skills as sk
from ..agents import core_agents
from ..models import (Alert, Automation, AutomationRun, BudgetLine, Contract, Document, Memory, Opportunity,
                      Project, SkillState, Task, User)
from ..permissions import allowed_entity_ids, can_access_entity, decide
from .app import _ser, current_user, entity_or_403

r = APIRouter(prefix="/api")


def writer(db: Session, u: User, entity_id: int | None = None, action: str = "task.create"):
    """Acción directa de un usuario humano en la UI: exige rol con escritura y modo que no sea solo lectura."""
    if entity_id is not None:
        entity_or_403(db, u, entity_id)
    if u.role not in ("owner", "admin", "manager"):
        raise HTTPException(403, "Rol sin permisos de escritura")
    if u.mode in ("consulta", "auditor"):
        raise HTTPException(403, f"El modo '{u.mode}' no permite modificar registros")


def owned(db, u, model, oid):
    o = db.get(model, oid)
    if not o:
        raise HTTPException(404, "No existe")
    if not can_access_entity(db, u, o.entity_id):
        raise HTTPException(404, "No existe")
    return o


# ---------- contratos ----------
class ContractIn(BaseModel):
    entity_id: int
    title: str = Field(min_length=2, max_length=500)
    counterparty: str = ""
    start_date: date | None = None
    end_date: date | None = None
    value: float | None = Field(None, ge=0)
    notice_days: int = Field(60, ge=0, le=720)
    notes: str = ""


C_FIELDS = ["id", "entity_id", "title", "counterparty", "start_date", "end_date", "value", "notice_days", "status", "notes"]


@r.post("/contracts", status_code=201)
def add_contract(b: ContractIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    if b.start_date and b.end_date and b.end_date < b.start_date:
        raise HTTPException(422, "La fecha final es anterior a la inicial")
    c = Contract(**b.model_dump())
    db.add(c); db.commit()
    audit.log(db, u.id, c.entity_id, "contract.created", {"id": c.id})
    return {"id": c.id}


@r.get("/contracts")
def list_contracts(expiring_days: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    q = select(Contract).where(Contract.entity_id.in_(ids)).order_by(Contract.end_date.is_(None), Contract.end_date)
    rows = list(db.scalars(q))
    if expiring_days is not None:
        lim = date.today() + timedelta(days=expiring_days)
        rows = [c for c in rows if c.end_date and c.status == "vigente" and c.end_date <= lim]
    return [_ser(c, C_FIELDS) for c in rows]


@r.patch("/contracts/{cid}/status")
def contract_status(cid: int, status: str, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    c = owned(db, u, Contract, cid)
    writer(db, u, c.entity_id)
    if status not in ("vigente", "vencido", "terminado"):
        raise HTTPException(422, "Estado inválido")
    c.status = status; db.commit()
    audit.log(db, u.id, c.entity_id, "contract.status", {"id": cid, "status": status})
    return {"ok": True}


# ---------- documentos ----------
@r.post("/documents", status_code=201)
async def upload_doc(entity_id: int = Form(...), file: UploadFile = File(...), u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, entity_id)
    data = await file.read(files.MAX_BYTES + 1)
    name = Path(file.filename or "archivo").name
    try:
        ext = files.validate_upload(name, data)
        text = files.extract_text(ext, data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception:
        raise HTTPException(422, "No se pudo leer el archivo (¿dañado o protegido?)")
    sha = hashlib.sha256(data).hexdigest()
    dup = db.scalar(select(Document.id).where(Document.entity_id == entity_id, Document.sha256 == sha))
    d = Document(entity_id=entity_id, filename=name, mime=files.MIME[ext], size=len(data), sha256=sha,
                 blob=files.encrypt(data), text=text, uploaded_by=u.id)
    db.add(d); db.commit()
    audit.log(db, u.id, entity_id, "document.uploaded", {"id": d.id, "sha256": sha, "duplicate_of": dup})
    return {"id": d.id, "duplicate_of": dup, "chars_extracted": len(text),
            "warning": None if text.strip() else "No se extrajo texto (¿PDF escaneado? OCR no está implementado)"}


@r.get("/documents")
def list_docs(entity_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    q = select(Document).where(Document.entity_id.in_(ids))
    if entity_id is not None:
        entity_or_403(db, u, entity_id); q = q.where(Document.entity_id == entity_id)
    return [_ser(d, ["id", "entity_id", "filename", "mime", "size", "sha256", "created_at"]) for d in db.scalars(q.order_by(Document.id.desc()))]


@r.get("/documents/{did}/download")
def download_doc(did: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    d = owned(db, u, Document, did)
    audit.log(db, u.id, d.entity_id, "document.downloaded", {"id": did})
    return Response(files.decrypt(d.blob), media_type=d.mime, headers={"Content-Disposition": f'attachment; filename="{d.filename}"'})


def doc_search(db: Session, u: User, q: str, entity_id: int | None = None, limit: int = 20) -> list[dict]:
    """Búsqueda por palabras clave que cita documento, página y fragmento."""
    ids = allowed_entity_ids(db, u)
    terms = re.findall(r"\w{3,}", q.lower())
    out = []
    if not terms:
        return out
    for d in db.scalars(select(Document).where(Document.entity_id.in_(ids))):
        if entity_id is not None and d.entity_id != entity_id:
            continue
        for pn, page in enumerate(d.text.split("\f"), 1):
            low = page.lower()
            score = sum(low.count(t) for t in terms)
            if score:
                i = min((low.find(t) for t in terms if t in low))
                out.append({"score": score, "document_id": d.id, "filename": d.filename, "page": pn,
                            "snippet": page[max(0, i - 80): i + 200].replace("\n", " "), "ref": f"document:{d.id}"})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


@r.get("/documents/search/query")
def search_docs(q: str, entity_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if entity_id is not None:
        entity_or_403(db, u, entity_id)
    return doc_search(db, u, q, entity_id)


class GenIn(BaseModel):
    title: str
    body: str = ""
    format: str = Field(pattern="^(docx|xlsx|pdf|csv|md|pptx)$")
    entity_id: int | None = None
    save: bool = False
    sign: bool = False  # incluir bloque de firma del firmante autorizado de la entidad


@r.post("/documents/generate")
def generate(b: GenIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if b.save:
        if b.entity_id is None:
            raise HTTPException(422, "Para guardar indique entity_id")
        writer(db, u, b.entity_id)
    rows = [[ln] for ln in b.body.split("\n")] if b.format in ("csv", "xlsx") else None
    lh = None
    if b.entity_id is not None:
        entity_or_403(db, u, b.entity_id)
        from ..models import Entity
        lh = dict((db.get(Entity, b.entity_id).meta or {}).get("letterhead") or {})
        if not b.sign:
            lh.pop("signer_name", None); lh.pop("signer_role", None)
        elif not lh.get("signer_name"):
            raise HTTPException(422, "La entidad no tiene firmante autorizado configurado")
        elif u.role not in ("owner", "admin"):
            raise HTTPException(403, "Solo propietario/administrador puede firmar documentos")
    try:
        data = files.build(b.format, b.title, b.body, rows, lh)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if b.save:
        db.add(Document(entity_id=b.entity_id, filename=f"{re.sub(r'[^A-Za-z0-9_-]+', '_', b.title)[:60]}.{b.format}",
                        mime=files.MIME.get(b.format, "text/csv"), size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                        blob=files.encrypt(data), text=files.extract_text(b.format, data) if b.format not in ("csv", "md") else b.body, uploaded_by=u.id))
        db.commit()
    audit.log(db, u.id, b.entity_id, "document.generated", {"format": b.format, "saved": b.save})
    mime = files.MIME.get(b.format, "text/csv")
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="documento.{b.format}"'})


@r.get("/briefing/export")
def export_briefing(format: str = "pdf", u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if format not in ("docx", "pdf", "md"):
        raise HTTPException(422, "Formato: docx, pdf o md")
    res = core_agents.briefing(db, u)
    data = files.build(format, "JARVIS Daily Briefing", res.text)
    return Response(data, media_type=files.MIME[format], headers={"Content-Disposition": f'attachment; filename="briefing.{format}"'})


# ---------- presupuesto ----------
class BudgetIn(BaseModel):
    entity_id: int
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    concept: str
    budgeted: float = Field(ge=0)
    executed: float = Field(0, ge=0)


@r.post("/budget", status_code=201)
def add_budget(b: BudgetIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    x = BudgetLine(**b.model_dump()); db.add(x); db.commit()
    audit.log(db, u.id, b.entity_id, "budget.line", {"id": x.id})
    return {"id": x.id}


def variance(db: Session, u: User, entity_id: int | None = None, threshold_pct: float = 10.0):
    ids = allowed_entity_ids(db, u)
    q = select(BudgetLine).where(BudgetLine.entity_id.in_(ids))
    if entity_id is not None:
        q = q.where(BudgetLine.entity_id == entity_id)
    lines = []
    for b in db.scalars(q.order_by(BudgetLine.period, BudgetLine.concept)):
        diff = b.executed - b.budgeted
        pct = (diff / b.budgeted * 100) if b.budgeted else None
        lines.append({"id": b.id, "entity_id": b.entity_id, "period": b.period, "concept": b.concept, "budgeted": b.budgeted,
                      "executed": b.executed, "difference": diff, "pct": None if pct is None else round(pct, 2),
                      "over_threshold": bool(pct is not None and pct > threshold_pct)})
    tb, te = sum(x["budgeted"] for x in lines), sum(x["executed"] for x in lines)
    return {"lines": lines, "total_budgeted": tb, "total_executed": te, "total_pct": round((te - tb) / tb * 100, 2) if tb else None,
            "note": "Cálculo directo sobre las líneas cargadas; 'ejecutado' es el dato ingresado, no verificado contra contabilidad."}


@r.get("/budget/variance")
def budget_variance(entity_id: int | None = None, threshold_pct: float = 10.0, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if entity_id is not None:
        entity_or_403(db, u, entity_id)
    return variance(db, u, entity_id, threshold_pct)


# ---------- proyectos / kanban ----------
class ProjectIn(BaseModel):
    entity_id: int
    name: str = Field(min_length=2)
    description: str = ""
    budget: float | None = None


@r.post("/projects", status_code=201)
def add_project(b: ProjectIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    p = Project(**b.model_dump()); db.add(p); db.commit()
    audit.log(db, u.id, b.entity_id, "project.created", {"id": p.id})
    return {"id": p.id}


@r.get("/projects")
def list_projects(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    return [_ser(p, ["id", "entity_id", "name", "description", "status", "budget"]) for p in db.scalars(select(Project).where(Project.entity_id.in_(ids)))]


@r.post("/projects/{pid}/tasks/{tid}")
def link_task(pid: int, tid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    p, t = owned(db, u, Project, pid), owned(db, u, Task, tid)
    writer(db, u, p.entity_id)
    if t.entity_id != p.entity_id:
        raise HTTPException(422, "Tarea y proyecto son de entidades distintas")
    t.project_id = pid; db.commit()
    return {"ok": True}


@r.get("/projects/{pid}/kanban")
def kanban(pid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    p = owned(db, u, Project, pid)
    cols = {"pendiente": [], "en_curso": [], "hecha": [], "cancelada": []}
    for t in db.scalars(select(Task).where(Task.project_id == p.id)):
        cols[t.status].append(_ser(t, ["id", "title", "priority", "due_date"]))
    return {"project": p.name, "columns": cols}


# ---------- CRM ----------
class OppIn(BaseModel):
    entity_id: int
    name: str
    stage: str = Field("detectada", pattern="^(detectada|contacto|propuesta|negociacion|ganada|perdida)$")
    value: float | None = None
    next_action: str = ""
    next_action_date: date | None = None
    source: str = ""


@r.post("/opportunities", status_code=201)
def add_opp(b: OppIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    writer(db, u, b.entity_id)
    o = Opportunity(**b.model_dump()); db.add(o); db.commit()
    audit.log(db, u.id, b.entity_id, "opportunity.created", {"id": o.id})
    return {"id": o.id}


@r.get("/opportunities")
def list_opps(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    return [_ser(o, ["id", "entity_id", "name", "stage", "value", "next_action", "next_action_date", "source"]) for o in db.scalars(select(Opportunity).where(Opportunity.entity_id.in_(ids)))]


@r.patch("/opportunities/{oid}/stage")
def opp_stage(oid: int, stage: str, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    o = owned(db, u, Opportunity, oid)
    writer(db, u, o.entity_id)
    if stage not in ("detectada", "contacto", "propuesta", "negociacion", "ganada", "perdida"):
        raise HTTPException(422, "Etapa inválida")
    o.stage = stage; db.commit()
    audit.log(db, u.id, o.entity_id, "opportunity.stage", {"id": oid, "stage": stage})
    return {"ok": True}


# ---------- automatizaciones ----------
class AutoIn(BaseModel):
    name: str
    kind: str
    entity_id: int | None = None
    params: dict = {}
    interval_minutes: int = Field(1440, ge=1, le=525600)


@r.post("/automations", status_code=201)
def add_auto(b: AutoIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if b.kind not in automation.KINDS:
        raise HTTPException(422, f"Tipo inválido. Opciones: {sorted(automation.KINDS)}")
    writer(db, u, b.entity_id)
    if u.autonomy_level < 3:
        raise HTTPException(403, "Crear automatizaciones requiere nivel de autonomía 3 o superior")
    a = Automation(**b.model_dump(), owner_id=u.id); db.add(a); db.commit()
    audit.log(db, u.id, b.entity_id, "automation.created", {"id": a.id, "kind": b.kind})
    return {"id": a.id}


@r.get("/automations")
def list_autos(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    return [_ser(a, ["id", "name", "kind", "entity_id", "params", "interval_minutes", "enabled", "last_run", "consecutive_failures"])
            for a in db.scalars(select(Automation).where(Automation.owner_id == u.id))]


def _mine(db, u, aid):
    a = db.get(Automation, aid)
    if not a or a.owner_id != u.id:
        raise HTTPException(404, "No existe")
    return a


@r.post("/automations/{aid}/run")
def run_auto(aid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    a = _mine(db, u, aid)
    run = automation.run_automation(db, a)
    return _ser(run, ["id", "status", "created", "output"])


@r.post("/automations/{aid}/toggle")
def toggle_auto(aid: int, enabled: bool, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    a = _mine(db, u, aid)
    a.enabled = enabled
    if enabled:
        a.consecutive_failures = 0
    db.commit()
    audit.log(db, u.id, a.entity_id, "automation.toggled", {"id": aid, "enabled": enabled})
    return {"enabled": a.enabled}


@r.get("/automations/{aid}/history")
def auto_history(aid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    a = _mine(db, u, aid)
    return [_ser(x, ["id", "started_at", "status", "created", "output"]) for x in
            db.scalars(select(AutomationRun).where(AutomationRun.automation_id == a.id).order_by(AutomationRun.id.desc()).limit(50))]


# ---------- skills ----------
def _skill_dirs(app_state=None):
    return sk.DIRS


@r.get("/skills")
def list_skills(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    st = {s.name: s.enabled for s in db.scalars(select(SkillState))}
    return [{**s, "enabled": st.get(s["name"], False)} for s in sk.discover()]


@r.post("/skills/{name}/enable")
def skill_enable(name: str, enabled: bool = True, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if u.role not in ("owner", "admin"):
        raise HTTPException(403, "Solo propietario/administrador")
    found = next((s for s in sk.discover() if s["name"] == name and s["valid"]), None)
    if not found:
        raise HTTPException(404, "Skill no encontrada o inválida")
    if enabled and any(f["severity"] == "alta" for f in found["findings"]):
        raise HTTPException(422, "Skill con hallazgos de seguridad altos: no se puede activar")
    row = db.get(SkillState, name) or SkillState(name=name)
    row.enabled = enabled; db.add(row); db.commit()
    audit.log(db, u.id, None, "skill.toggled", {"name": name, "enabled": enabled})
    return {"name": name, "enabled": enabled}


class SkillIn(BaseModel):
    content: str = Field(max_length=100_000)


@r.post("/skills/review")
def skill_review(b: SkillIn, u: User = Depends(current_user)):
    try:
        return sk.self_test(b.content)
    except ValueError as e:
        raise HTTPException(422, str(e))


@r.post("/skills/import", status_code=201)
def skill_import(b: SkillIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    if u.role not in ("owner", "admin"):
        raise HTTPException(403, "Solo propietario/administrador")
    try:
        meta, _ = sk.parse(b.content)
    except ValueError as e:
        raise HTTPException(422, str(e))
    f = sk.review(b.content)
    if any(x["severity"] == "alta" for x in f):
        audit.log(db, u.id, None, "skill.import_rejected", {"name": meta["name"], "findings": f})
        raise HTTPException(422, {"error": "Rechazada por revisión de seguridad", "findings": f})
    d = sk.DIRS[0] / meta["name"]
    if d.exists():
        raise HTTPException(409, "Ya existe una skill con ese nombre")
    d.mkdir(parents=True); (d / "SKILL.md").write_text(b.content, encoding="utf-8")
    db.add(SkillState(name=meta["name"], enabled=False)); db.commit()
    audit.log(db, u.id, None, "skill.imported", {"name": meta["name"]})
    return {"name": meta["name"], "enabled": False, "findings": f}


# ---------- búsqueda universal ----------
@r.get("/search")
def universal(q: str, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    ids = allowed_entity_ids(db, u)
    like = f"%{q}%"
    res = []
    for T, f, kind in ((Task, Task.title, "task"), (Contract, Contract.title, "contract"), (Alert, Alert.title, "alert"),
                       (Opportunity, Opportunity.name, "opportunity"), (Project, Project.name, "project")):
        for o in db.scalars(select(T).where(T.entity_id.in_(ids), f.ilike(like)).limit(10)):
            res.append({"type": kind, "ref": f"{kind}:{o.id}", "title": getattr(o, "title", None) or o.name, "entity_id": o.entity_id})
    for d in doc_search(db, u, q, None, 10):
        res.append({"type": "document", "ref": d["ref"], "title": f"{d['filename']} p.{d['page']}", "snippet": d["snippet"]})
    from .. import memory as mem
    for m in mem.search(db, u, q, None, 10):
        res.append({"type": "memory", "ref": f"memory:{m.id}", "title": m.content[:120]})
    return res


class LetterheadIn(BaseModel):
    org: str = ""
    subtitle: str = ""
    footer: str = ""
    logo_b64: str | None = Field(None, max_length=3_000_000)
    signer_name: str = ""
    signer_role: str = ""


@r.put("/entities/{eid}/letterhead")
def set_letterhead(eid: int, b: LetterheadIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
    from ..models import Entity
    entity_or_403(db, u, eid)
    if u.role not in ("owner", "admin"):
        raise HTTPException(403, "Solo propietario/administrador")
    try:
        files.build("pdf", "prueba", "x", None, b.model_dump())  # valida logo y firma antes de guardar
        files.build("docx", "prueba", "x", None, b.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception:
        raise HTTPException(422, "Logo no es una imagen válida (use PNG o JPG)")
    e = db.get(Entity, eid)
    e.meta = {**(e.meta or {}), "letterhead": b.model_dump(exclude_none=True)}
    db.commit()
    audit.log(db, u.id, eid, "letterhead.updated", {"signer": b.signer_name, "has_logo": bool(b.logo_b64)})
    return {"ok": True}
