import os
from datetime import date
from pathlib import Path

import jwt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, db as dbm, executors, memory as mem, model_router, orchestrator, security
from ..agents import core_agents, registry
from ..config import get_settings
from ..models import Alert, Approval, AuditLog, Entity, Membership, Memory, Run, Task, User
from ..permissions import ACTIONS, allowed_entity_ids, can_access_entity, decide

bearer = HTTPBearer(auto_error=False)
WEB = Path(__file__).resolve().parents[2] / "apps" / "web"


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(dbm.get_db)) -> User:
    if not cred:
        raise HTTPException(401, "No autenticado")
    try:
        p = security.decode_token(cred.credentials)
    except jwt.PyJWTError:
        raise HTTPException(401, "Token inválido o vencido")
    u = db.get(User, int(p["sub"]))
    if not u or not u.active or u.token_version != p.get("tv"):
        raise HTTPException(401, "Sesión revocada")
    return u


def entity_or_403(db, user, entity_id):
    if not can_access_entity(db, user, entity_id):
        raise HTTPException(403, "Sin acceso a esta entidad")


def guard(db, user, action, entity_id=None):
    verdict, why = decide(user, action)
    if verdict == "deny":
        audit.log(db, user.id, entity_id, "denied", {"action": action, "why": why})
        raise HTTPException(403, why)
    return verdict


class BootstrapIn(BaseModel):
    email: EmailStr
    name: str
    password: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    otp: str | None = None


class EntityIn(BaseModel):
    kind: str = Field(pattern="^(empresa|copropiedad|proyecto|personal)$")
    name: str = Field(min_length=2, max_length=255)
    meta: dict = {}


class TaskIn(BaseModel):
    entity_id: int
    title: str = Field(min_length=1, max_length=500)
    description: str = ""
    priority: str = Field("media", pattern="^(critica|alta|media|baja)$")
    due_date: date | None = None


class TaskPatch(BaseModel):
    status: str | None = Field(None, pattern="^(pendiente|en_curso|hecha|cancelada)$")
    priority: str | None = Field(None, pattern="^(critica|alta|media|baja)$")
    due_date: date | None = None


class AlertIn(BaseModel):
    entity_id: int
    severity: str = Field(pattern="^(critica|alta|media|informativa)$")
    title: str
    description: str = ""
    source: str = "manual"
    due_date: date | None = None
    suggested_action: str = ""
    evidence: str = ""


class MemoryIn(BaseModel):
    scope: str = Field(pattern="^(personal|empresa|copropiedad|proyecto|decision)$")
    entity_id: int | None = None
    content: str = Field(min_length=1)
    source: str = "usuario"
    confidence: float = Field(1.0, ge=0, le=1)


class CommandIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    entity_id: int | None = None


class DecisionIn(BaseModel):
    approve: bool


class SettingsIn(BaseModel):
    autonomy_level: int | None = Field(None, ge=0, le=5)
    mode: str | None = Field(None, pattern="^(consulta|copiloto|ejecutivo|automatico|auditor|privado|emergencia|concentracion)$")


def _ser(o, fields):
    return {f: (v.isoformat() if hasattr(v := getattr(o, f), "isoformat") else v) for f in fields}


def create_app(database_url: str | None = None) -> FastAPI:
    dbm.configure(database_url)
    app = FastAPI(title="JARVIS 360° AI", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    # ---------- auth ----------
    @app.get("/api/auth/state")
    def auth_state(db: Session = Depends(dbm.get_db)):
        return {"bootstrapped": db.scalar(select(User.id).limit(1)) is not None}

    @app.post("/api/auth/bootstrap")
    def bootstrap(b: BootstrapIn, db: Session = Depends(dbm.get_db)):
        if db.scalar(select(User.id).limit(1)) is not None:
            raise HTTPException(409, "Ya existe un usuario propietario")
        try:
            security.validate_password_strength(b.password)
        except ValueError as e:
            raise HTTPException(422, str(e))
        u = User(email=b.email.lower(), name=b.name, password_hash=security.hash_password(b.password),
                 role="owner", autonomy_level=3, mode="copiloto")
        db.add(u)
        db.commit()
        audit.log(db, u.id, None, "auth.bootstrap", {"email": u.email})
        return {"id": u.id}

    @app.post("/api/auth/login")
    def login(b: LoginIn, db: Session = Depends(dbm.get_db)):
        email = b.email.lower()
        if security.is_locked(email):
            raise HTTPException(429, "Demasiados intentos; espere 15 minutos")
        u = db.scalar(select(User).where(User.email == email))
        if not u or not u.active or not security.verify_password(u.password_hash, b.password):
            security.register_failure(email)
            audit.log(db, u.id if u else None, None, "auth.failed", {"email": email})
            raise HTTPException(401, "Credenciales inválidas")
        if u.mfa_enabled:
            if not b.otp:
                raise HTTPException(401, "mfa_required")
            if not security.verify_totp(u.totp_secret, b.otp):
                security.register_failure(email)
                raise HTTPException(401, "Código MFA inválido")
        security.clear_failures(email)
        audit.log(db, u.id, None, "auth.login", {})
        return {"token": security.create_token(u.id, u.token_version)}

    @app.post("/api/auth/logout-all")
    def logout_all(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        u.token_version += 1
        db.commit()
        audit.log(db, u.id, None, "auth.revoke_sessions", {})
        return {"ok": True}

    @app.post("/api/auth/mfa/setup")
    def mfa_setup(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if u.mfa_enabled:
            raise HTTPException(409, "MFA ya activo")
        u.totp_secret = security.new_totp_secret()
        db.commit()
        return {"secret": u.totp_secret, "uri": security.totp_uri(u.totp_secret, u.email)}

    @app.post("/api/auth/mfa/enable")
    def mfa_enable(code: dict, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if not u.totp_secret or not security.verify_totp(u.totp_secret, str(code.get("code", ""))):
            raise HTTPException(400, "Código inválido")
        u.mfa_enabled = True
        db.commit()
        audit.log(db, u.id, None, "auth.mfa_enabled", {})
        return {"ok": True}

    @app.get("/api/me")
    def me(u: User = Depends(current_user)):
        return _ser(u, ["id", "email", "name", "role", "autonomy_level", "mode", "mfa_enabled"])

    @app.patch("/api/me/settings")
    def my_settings(s: SettingsIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if u.role != "owner":
            raise HTTPException(403, "Solo el propietario cambia su autonomía")
        if s.autonomy_level is not None:
            u.autonomy_level = s.autonomy_level
        if s.mode:
            u.mode = s.mode
        db.commit()
        audit.log(db, u.id, None, "settings.changed", s.model_dump(exclude_none=True))
        return _ser(u, ["autonomy_level", "mode"])

    # ---------- entidades ----------
    @app.get("/api/entities")
    def list_entities(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        ids = allowed_entity_ids(db, u)
        return [_ser(e, ["id", "kind", "name", "active"]) for e in db.scalars(select(Entity).where(Entity.id.in_(ids)))]

    @app.post("/api/entities", status_code=201)
    def create_entity(b: EntityIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if u.role not in ("owner", "admin"):
            raise HTTPException(403, "Solo propietario/administrador crea entidades")
        e = Entity(kind=b.kind, name=b.name, meta=b.meta)
        db.add(e)
        db.commit()
        db.add(Membership(user_id=u.id, entity_id=e.id, role=u.role))
        db.commit()
        audit.log(db, u.id, e.id, "entity.created", {"name": e.name})
        return _ser(e, ["id", "kind", "name"])

    # ---------- tareas ----------
    @app.get("/api/tasks")
    def list_tasks(entity_id: int | None = None, status: str | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        ids = allowed_entity_ids(db, u)
        q = select(Task).where(Task.entity_id.in_(ids))
        if entity_id is not None:
            entity_or_403(db, u, entity_id)
            q = q.where(Task.entity_id == entity_id)
        if status:
            q = q.where(Task.status == status)
        return [_ser(t, ["id", "entity_id", "title", "description", "status", "priority", "due_date", "source"]) for t in db.scalars(q.order_by(Task.due_date.is_(None), Task.due_date))]

    @app.post("/api/tasks", status_code=201)
    def create_task(b: TaskIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        entity_or_403(db, u, b.entity_id)
        payload = {"entity_id": b.entity_id, "title": b.title, "description": b.description, "priority": b.priority,
                   "due_date": b.due_date.isoformat() if b.due_date else None, "source": "manual"}
        # Acción directa del usuario humano: queda autorizada si su rol puede escribir.
        if u.role not in ("owner", "admin", "manager"):
            raise HTTPException(403, "Rol sin permisos de escritura")
        ok, ref = executors.execute(db, u, "task.create", payload)
        return {"ref": ref, "id": int(ref.split(":")[1])}

    @app.patch("/api/tasks/{tid}")
    def patch_task(tid: int, b: TaskPatch, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        t = db.get(Task, tid)
        if not t:
            raise HTTPException(404, "No existe")
        entity_or_403(db, u, t.entity_id)
        if u.role not in ("owner", "admin", "manager"):
            raise HTTPException(403, "Rol sin permisos de escritura")
        for k, v in b.model_dump(exclude_unset=True).items():
            setattr(t, k, v)
        db.commit()
        audit.log(db, u.id, t.entity_id, "task.updated", {"id": t.id, **b.model_dump(exclude_unset=True, mode="json")})
        return _ser(t, ["id", "status", "priority", "due_date"])

    # ---------- alertas ----------
    @app.get("/api/alerts")
    def list_alerts(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        ids = allowed_entity_ids(db, u)
        return [_ser(a, ["id", "entity_id", "severity", "title", "description", "source", "due_date", "suggested_action", "evidence", "status"])
                for a in db.scalars(select(Alert).where(Alert.entity_id.in_(ids)).order_by(Alert.id.desc()))]

    @app.post("/api/alerts", status_code=201)
    def create_alert(b: AlertIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        entity_or_403(db, u, b.entity_id)
        guard(db, u, "alert.create", b.entity_id)
        a = Alert(**b.model_dump())
        db.add(a)
        db.commit()
        audit.log(db, u.id, a.entity_id, "alert.created", {"id": a.id, "severity": a.severity})
        return {"id": a.id}

    @app.post("/api/alerts/{aid}/ack")
    def ack_alert(aid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        a = db.get(Alert, aid)
        if not a:
            raise HTTPException(404, "No existe")
        entity_or_403(db, u, a.entity_id)
        guard(db, u, "alert.ack", a.entity_id)
        a.status = "reconocida"
        db.commit()
        audit.log(db, u.id, a.entity_id, "alert.ack", {"id": a.id})
        return {"ok": True}

    # ---------- memoria ----------
    @app.post("/api/memory", status_code=201)
    def add_memory(b: MemoryIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if b.entity_id is not None:
            entity_or_403(db, u, b.entity_id)
        guard(db, u, "memory.write", b.entity_id)
        ok, ref = executors.execute(db, u, "memory.write", b.model_dump())
        return {"ref": ref}

    @app.get("/api/memory")
    def search_memory(q: str = "", entity_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if entity_id is not None:
            entity_or_403(db, u, entity_id)
        return [_ser(m, ["id", "scope", "entity_id", "content", "source", "confidence", "created_at"]) for m in mem.search(db, u, q, entity_id, 50)]

    @app.delete("/api/memory/{mid}")
    def delete_memory(mid: int, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        m = db.get(Memory, mid)
        if not m or (m.entity_id is not None and not can_access_entity(db, u, m.entity_id)) or (m.entity_id is None and m.owner_id != u.id):
            raise HTTPException(404, "No existe")
        db.delete(m)
        db.commit()
        audit.log(db, u.id, m.entity_id, "memory.deleted", {"id": mid})
        return {"ok": True}

    @app.get("/api/memory/export")
    def export_memory(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        audit.log(db, u.id, None, "memory.export", {})
        return [_ser(m, ["id", "scope", "entity_id", "content", "source", "confidence", "created_at"]) for m in mem.search(db, u, "", None, 100000)]

    # ---------- aprobaciones ----------
    @app.get("/api/approvals")
    def list_approvals(status: str = "pendiente", u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        ids = allowed_entity_ids(db, u)
        rows = db.scalars(select(Approval).where(Approval.status == status).order_by(Approval.id.desc()))
        return [_ser(a, ["id", "entity_id", "action", "summary", "risk", "status", "payload", "result"]) for a in rows
                if a.entity_id is None or a.entity_id in ids]

    @app.post("/api/approvals/{aid}/decide")
    def decide_approval(aid: int, d: DecisionIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        a = db.get(Approval, aid)
        if not a or (a.entity_id is not None and not can_access_entity(db, u, a.entity_id)):
            raise HTTPException(404, "No existe")
        if u.role not in ("owner", "admin"):
            raise HTTPException(403, "Solo propietario/administrador aprueba")
        if a.status != "pendiente":
            raise HTTPException(409, "Ya fue resuelta")
        a.decided_by = u.id
        if not d.approve:
            a.status, a.result = "rechazada", "Rechazada por el usuario"
        else:
            try:
                ok, res = executors.execute(db, u, a.action, a.payload)
                a.status = "ejecutada" if ok else "aprobada_sin_conector"
                a.result = res
            except Exception as e:
                a.status, a.result = "fallida", f"{type(e).__name__}: {e}"
        db.commit()
        audit.log(db, u.id, a.entity_id, "approval.decided", {"id": a.id, "approve": d.approve, "status": a.status})
        return _ser(a, ["id", "status", "result"])

    # ---------- orquestador ----------
    @app.post("/api/command")
    def command(b: CommandIn, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if b.entity_id is not None:
            entity_or_403(db, u, b.entity_id)
        return orchestrator.handle(db, u, b.text, b.entity_id)

    @app.get("/api/briefing")
    def briefing(entity_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        try:
            r = core_agents.briefing(db, u, entity_id)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        return {"text": r.text, "sources": r.sources, "inferences": r.inferences, "data": r.data}

    @app.get("/api/runs")
    def runs(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        return [_ser(r, ["id", "request", "intent", "status", "steps", "created_at"]) for r in
                db.scalars(select(Run).where(Run.user_id == u.id).order_by(Run.created_at.desc()).limit(50))]

    # ---------- observabilidad ----------
    @app.get("/api/agents")
    def agents(u: User = Depends(current_user)):
        return registry.matrix()

    @app.get("/api/permissions/catalog")
    def perm_catalog(u: User = Depends(current_user)):
        return [{"action": a.name, "decision": decide(u, a.name)[0], "reason": decide(u, a.name)[1], "risk": a.risk} for a in ACTIONS.values()]

    @app.get("/api/integrations")
    def integrations(u: User = Depends(current_user)):
        s = get_settings()
        def st(cfg): return "configurada (sin probar)" if cfg else "pendiente de credenciales"
        return [{"name": "Claude API", "status": st(s.anthropic_api_key)},
                {"name": "OpenAI / Gemini / modelos locales", "status": "pendiente de implementación"},
                {"name": "Gmail / Outlook", "status": "pendiente de credenciales (OAuth no implementado)"},
                {"name": "Google Drive / OneDrive", "status": "pendiente de credenciales (OAuth no implementado)"},
                {"name": "Calendarios", "status": "pendiente de credenciales (OAuth no implementado)"},
                {"name": "WhatsApp / Telegram", "status": "pendiente de implementación"},
                {"name": "GitHub", "status": "pendiente de implementación"}]

    @app.get("/api/system/status")
    def system_status(u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        s = get_settings()
        return {"version": "0.1.0", "env": s.env, "database": s.database_url.split(":")[0],
                "ai_providers": model_router.available_providers(), "ai_spend_month_usd": model_router.month_spend(db),
                "ai_budget_month_usd": s.monthly_budget_usd, "audit": audit.verify_chain(db),
                "runs_failed": len(list(db.scalars(select(Run.id).where(Run.status == "fallida")))),
                "backups": "no configuradas (ver docs/INSTALACION.md)"}

    @app.get("/api/audit")
    def audit_list(limit: int = 100, u: User = Depends(current_user), db: Session = Depends(dbm.get_db)):
        if u.role not in ("owner", "admin"):
            raise HTTPException(403, "Solo propietario/administrador")
        ids = allowed_entity_ids(db, u)
        rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)))
        return [_ser(r, ["id", "ts", "user_id", "entity_id", "action", "detail"]) for r in rows if r.entity_id is None or r.entity_id in ids]

    from .routes_ext import r as ext_router
    app.include_router(ext_router)
    from .routes_ph import r as ph_router
    app.include_router(ph_router)
    from .routes_legal import r as legal_router
    app.include_router(legal_router)
    if os.getenv("JARVIS_WORKER") == "1":
        from ..automation import start_worker
        start_worker()

    if WEB.exists():
        @app.get("/")
        def index():
            return FileResponse(WEB / "index.html")
        app.mount("/", StaticFiles(directory=WEB), name="web")
    return app


def app_factory() -> FastAPI:  # uvicorn --factory jarvis.api.app:app_factory
    return create_app()
