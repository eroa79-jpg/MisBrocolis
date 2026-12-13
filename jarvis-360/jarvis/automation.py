"""Motor de automatizaciones persistentes (worker). Corre en hilo propio o con `python -m jarvis.worker`."""
import threading
import time
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from .agents import core_agents
from .models import Alert, Automation, AutomationRun, BudgetLine, Contract, Task, User
from .permissions import decide

KINDS = {"contract_expiry", "overdue_tasks", "budget_variance", "daily_briefing", "overdue_receivables", "overdue_commitments", "legal_deadlines"}
MAX_FAILURES = 3


def _alert_once(db, entity_id, key, severity, title, desc, due=None, action="", evidence=""):
    """Evita duplicados: una alerta automática por clave mientras no esté cerrada."""
    if db.scalar(select(Alert.id).where(Alert.source == key, Alert.status != "cerrada")):
        return 0
    db.add(Alert(entity_id=entity_id, severity=severity, title=title, description=desc, source=key,
                 due_date=due, suggested_action=action, evidence=evidence))
    return 1


def _entities(db, a: Automation, user: User):
    from .permissions import allowed_entity_ids
    ids = allowed_entity_ids(db, user)
    return {a.entity_id} & ids if a.entity_id else ids


def execute(db: Session, a: Automation, user: User) -> tuple[int, str]:
    ids = _entities(db, a, user)
    n, out, today = 0, "", date.today()
    if a.kind == "contract_expiry":
        days = int(a.params.get("days", 60))
        for c in db.scalars(select(Contract).where(Contract.entity_id.in_(ids), Contract.status == "vigente", Contract.end_date.is_not(None))):
            left = (c.end_date - today).days
            if left <= max(days, c.notice_days) and left >= -30:
                sev = "critica" if left <= 15 else "alta" if left <= 30 else "media"
                lim = c.end_date - timedelta(days=c.notice_days)
                n += _alert_once(db, c.entity_id, f"auto:contract:{c.id}", sev, f"Contrato por vencer: {c.title}",
                                 f"Vence {c.end_date} ({left} días). Preaviso de no renovación: {c.notice_days} días (límite {lim}).",
                                 c.end_date, "Decidir renovación/terminación y notificar dentro del plazo contractual.",
                                 f"contract:{c.id}")
        out = f"{n} alertas nuevas de vencimiento"
    elif a.kind == "overdue_tasks":
        for t in db.scalars(select(Task).where(Task.entity_id.in_(ids), Task.status.in_(["pendiente", "en_curso"]), Task.due_date < today)):
            n += _alert_once(db, t.entity_id, f"auto:task:{t.id}", "alta" if t.priority in ("critica", "alta") else "media",
                             f"Tarea vencida: {t.title}", f"Venció el {t.due_date}.", t.due_date, "Reprogramar, delegar o cerrar.", f"task:{t.id}")
        out = f"{n} alertas nuevas de tareas vencidas"
    elif a.kind == "budget_variance":
        thr = float(a.params.get("threshold_pct", 10)) / 100
        for b in db.scalars(select(BudgetLine).where(BudgetLine.entity_id.in_(ids))):
            if b.budgeted > 0 and b.executed > b.budgeted * (1 + thr):
                pct = (b.executed / b.budgeted - 1) * 100
                n += _alert_once(db, b.entity_id, f"auto:budget:{b.id}", "alta" if pct > 25 else "media",
                                 f"Desviación presupuestal: {b.concept} ({b.period})",
                                 f"Ejecutado {b.executed:,.0f} vs presupuestado {b.budgeted:,.0f} (+{pct:.1f}%).", None,
                                 "Solicitar explicación y soportes; evaluar traslado presupuestal.", f"budget:{b.id}")
        out = f"{n} alertas nuevas de desviación"
    elif a.kind == "overdue_receivables":
        from .api.routes_ph import aging
        min_days = int(a.params.get("min_days", 90))
        for d in aging(db, user)["detail"]:
            if d["entity_id"] in ids and d["days_overdue"] >= min_days:
                n += _alert_once(db, d["entity_id"], f"auto:receivable:{d['id']}", "alta" if d["days_overdue"] > 120 else "media",
                                 f"Cartera vencida {d['days_overdue']} días: {d['debtor']}", f"Saldo {d['balance']:,.0f} ({d['concept']}).", None,
                                 "Gestionar cobro persuasivo; si procede, remitir a cobro jurídico previa decisión del administrador.", f"receivable:{d['id']}")
        out = f"{n} alertas nuevas de cartera"
    elif a.kind == "overdue_commitments":
        from .models import Commitment
        for c in db.scalars(select(Commitment).where(Commitment.entity_id.in_(ids), Commitment.status == "pendiente", Commitment.due_date < today)):
            n += _alert_once(db, c.entity_id, f"auto:commitment:{c.id}", "media", f"Compromiso vencido: {c.text[:80]}",
                             f"Responsable: {c.responsible or 'sin asignar'}; venció {c.due_date}.", c.due_date, "Solicitar avance al responsable.", f"commitment:{c.id}")
        out = f"{n} alertas nuevas de compromisos"
    elif a.kind == "legal_deadlines":
        from .api.routes_legal import deadlines
        for i in deadlines(db, user, int(a.params.get("horizon_days", 5)), a.entity_id):
            sev = "critica" if i["days_left"] <= 2 else "alta"
            n += _alert_once(db, i["entity_id"], f"auto:{i['ref']}", sev,
                             ("PLAZO VENCIDO: " if i["days_left"] < 0 else "Plazo próximo: ") + i["title"][:150],
                             f"Fecha límite {i['due']} ({i['days_left']} días).", i["due"],
                             "Responder/actuar dentro del plazo; consultar al abogado si aplica.", i["ref"])
        out = f"{n} alertas nuevas de plazos"
    elif a.kind == "daily_briefing":
        out = core_agents.briefing(db, user, a.entity_id).text
    db.commit()
    return n, out


def run_automation(db: Session, a: Automation) -> AutomationRun:
    user = db.get(User, a.owner_id)
    now = datetime.now(timezone.utc)
    a.last_run = now
    if not user or not user.active or decide(user, "alert.create")[0] == "deny":
        r = AutomationRun(automation_id=a.id, status="bloqueada", output="El propietario ya no tiene permisos suficientes")
    else:
        try:
            n, out = execute(db, a, user)
            r = AutomationRun(automation_id=a.id, status="ok", created=n, output=out)
            a.consecutive_failures = 0
        except Exception as e:
            db.rollback()
            a.last_run = now
            a.consecutive_failures += 1
            if a.consecutive_failures >= MAX_FAILURES:
                a.enabled = False  # desactivación automática tras fallos repetidos
            r = AutomationRun(automation_id=a.id, status="fallida", output=f"{type(e).__name__}: {e}")
    db.add(r)
    db.commit()
    audit.log(db, a.owner_id, a.entity_id, "automation.run", {"id": a.id, "status": r.status, "created": r.created})
    return r


def run_due(db: Session) -> int:
    now = datetime.now(timezone.utc)
    count = 0
    for a in db.scalars(select(Automation).where(Automation.enabled.is_(True))):
        lr = a.last_run.replace(tzinfo=timezone.utc) if a.last_run and a.last_run.tzinfo is None else a.last_run
        if lr is None or now - lr >= timedelta(minutes=a.interval_minutes):
            run_automation(db, a)
            count += 1
    return count


def start_worker(poll_seconds: int = 60) -> threading.Thread:
    from . import db as dbm

    def loop():
        while True:
            s = dbm.session()
            try:
                run_due(s)
            except Exception:
                pass
            finally:
                s.close()
            time.sleep(poll_seconds)
    t = threading.Thread(target=loop, daemon=True, name="jarvis-worker")
    t.start()
    return t
