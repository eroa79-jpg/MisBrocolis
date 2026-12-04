"""Ejecutores reales de acciones internas. Las externas solo existen si hay conector."""
from datetime import date

from sqlalchemy.orm import Session

from . import audit
from .models import Alert, Memory, Task, User
from .permissions import can_access_entity


def _task_create(db: Session, user: User, p: dict) -> str:
    if not can_access_entity(db, user, p["entity_id"]):
        raise PermissionError("Sin acceso a la entidad")
    due = date.fromisoformat(p["due_date"]) if p.get("due_date") else None
    t = Task(entity_id=p["entity_id"], title=p["title"], description=p.get("description", ""),
             priority=p.get("priority", "media"), due_date=due, created_by=user.id, source=p.get("source", "jarvis"))
    db.add(t)
    db.commit()
    return f"task:{t.id}"


def _memory_write(db: Session, user: User, p: dict) -> str:
    eid = p.get("entity_id")
    if eid is not None and not can_access_entity(db, user, eid):
        raise PermissionError("Sin acceso a la entidad")
    m = Memory(scope=p.get("scope", "personal"), entity_id=eid, owner_id=user.id, content=p["content"],
               source=p.get("source", "usuario"), confidence=p.get("confidence", 1.0))
    db.add(m)
    db.commit()
    return f"memory:{m.id}"


def _alert_ack(db: Session, user: User, p: dict) -> str:
    a = db.get(Alert, p["alert_id"])
    if not a or not can_access_entity(db, user, a.entity_id):
        raise PermissionError("Alerta inexistente o sin acceso")
    a.status = "reconocida"
    db.commit()
    return f"alert:{a.id}"


EXECUTORS = {"task.create": _task_create, "memory.write": _memory_write, "alert.ack": _alert_ack}


def execute(db: Session, user: User, action: str, payload: dict) -> tuple[bool, str]:
    """(ejecutada, referencia|motivo). Sin ejecutor => no se simula éxito."""
    fn = EXECUTORS.get(action)
    if fn is None:
        return False, f"No hay conector/ejecutor configurado para '{action}'. No se ejecutó nada."
    ref = fn(db, user, payload)
    audit.log(db, user.id, payload.get("entity_id"), f"exec.{action}", {"ref": ref})
    return True, ref


def request_or_run(db: Session, user: User, action: str, payload: dict, summary: str, entity_id=None):
    """Aplica la política de permisos: ejecuta, deja en bandeja de aprobación o rechaza."""
    from .models import Approval
    from .permissions import ACTIONS, decide
    verdict, why = decide(user, action)
    if verdict == "deny":
        audit.log(db, user.id, entity_id, "denied", {"action": action, "why": why})
        return {"verdict": "deny", "reason": why}
    if verdict == "approval":
        ap = Approval(entity_id=entity_id, action=action, payload=payload, summary=summary,
                      risk=ACTIONS[action].risk, requested_by=user.id)
        db.add(ap)
        db.commit()
        audit.log(db, user.id, entity_id, "approval.requested", {"id": ap.id, "action": action, "why": why})
        return {"verdict": "approval", "reason": why, "approval_id": ap.id}
    ok, ref = execute(db, user, action, payload)
    return {"verdict": "allow", "executed": ok, "ref": ref}
