"""Niveles de autonomía (0-5), modos de operación y acciones que SIEMPRE exigen aprobación."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Membership, User

WRITE_ROLES = {"owner", "admin", "manager"}


@dataclass(frozen=True)
class Action:
    name: str
    min_level: int
    external: bool = False
    always_approval: bool = False
    draft: bool = False
    risk: str = "medio"


ACTIONS: dict[str, Action] = {a.name: a for a in [
    Action("read", 0, risk="bajo"),
    Action("draft.create", 2, draft=True, risk="bajo"),
    Action("task.create", 3, risk="bajo"),
    Action("task.update", 3, risk="bajo"),
    Action("memory.write", 3, risk="bajo"),
    Action("alert.create", 3, risk="bajo"),
    Action("alert.ack", 3, risk="bajo"),
    Action("email.send", 4, external=True, risk="alto"),
    Action("document.send", 4, external=True, risk="alto"),
    # Siempre con aprobación específica, sin importar el nivel:
    Action("payment.execute", 4, external=True, always_approval=True, risk="critico"),
    Action("transfer.execute", 4, external=True, always_approval=True, risk="critico"),
    Action("purchase.execute", 4, external=True, always_approval=True, risk="critico"),
    Action("contract.sign", 4, external=True, always_approval=True, risk="critico"),
    Action("legal.file", 4, external=True, always_approval=True, risk="critico"),
    Action("delete.irreversible", 3, always_approval=True, risk="critico"),
    Action("permission.change", 3, always_approval=True, risk="critico"),
    Action("confidential.disclose", 4, external=True, always_approval=True, risk="critico"),
]}

READ_ONLY_MODES = {"consulta", "auditor"}


def decide(user: User, action_name: str) -> tuple[str, str]:
    """Devuelve ('allow'|'approval'|'deny', motivo)."""
    a = ACTIONS.get(action_name)
    if a is None:
        return "deny", f"Acción desconocida: {action_name}"
    if a.name == "read":
        return "allow", "Lectura"
    if user.role not in WRITE_ROLES:
        return "deny", "Rol sin permisos de escritura"
    if user.mode in READ_ONLY_MODES:
        return "deny", f"El modo '{user.mode}' no permite modificar registros"
    if user.autonomy_level < 2:
        return "deny", f"Nivel de autonomía {user.autonomy_level}: solo consulta/recomendaciones"
    if a.always_approval:
        return "approval", "Acción sensible: requiere aprobación específica"
    if user.autonomy_level < a.min_level:
        return "approval", f"Requiere nivel {a.min_level}; el usuario tiene {user.autonomy_level}"
    if user.mode == "copiloto" and not a.draft:
        return "approval", "Modo copiloto: las acciones se preparan para aprobación"
    if a.external and user.autonomy_level < 4:
        return "approval", "Acción externa requiere nivel 4"
    return "allow", "Autorizado por nivel y modo"


def allowed_entity_ids(db: Session, user: User) -> set[int]:
    return set(db.scalars(select(Membership.entity_id).where(Membership.user_id == user.id)))


def can_access_entity(db: Session, user: User, entity_id: int) -> bool:
    return entity_id in allowed_entity_ids(db, user)
