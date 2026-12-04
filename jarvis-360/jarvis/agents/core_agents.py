from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Alert, Approval, Entity, Task, User
from ..permissions import allowed_entity_ids

SEV_ORDER = {"critica": 0, "alta": 1, "media": 2, "informativa": 3}


@dataclass
class AgentResult:
    agent: str
    text: str
    sources: list[str] = field(default_factory=list)  # referencias "task:3", "alert:7"
    inferences: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)


def _scope(db, user, entity_id):
    ids = allowed_entity_ids(db, user)
    if entity_id is not None:
        if entity_id not in ids:
            raise PermissionError("Sin acceso a la entidad")
        return {entity_id}
    return ids


def briefing(db: Session, user: User, entity_id: int | None = None) -> AgentResult:
    ids = _scope(db, user, entity_id)
    today = date.today()
    tasks = list(db.scalars(select(Task).where(Task.entity_id.in_(ids), Task.status.in_(["pendiente", "en_curso"]))))
    overdue = [t for t in tasks if t.due_date and t.due_date < today]
    due_today = [t for t in tasks if t.due_date == today]
    upcoming = [t for t in tasks if t.due_date and today < t.due_date <= today + timedelta(days=7)]
    alerts = sorted(db.scalars(select(Alert).where(Alert.entity_id.in_(ids), Alert.status == "abierta")),
                    key=lambda a: (SEV_ORDER.get(a.severity, 9), a.due_date or date.max))
    approvals = list(db.scalars(select(Approval).where(Approval.status == "pendiente",
                                                       (Approval.entity_id.in_(ids)) | (Approval.entity_id.is_(None)))))
    names = {e.id: e.name for e in db.scalars(select(Entity).where(Entity.id.in_(ids)))}
    L = [f"JARVIS DAILY BRIEFING — {today.isoformat()}", ""]

    def fmt_t(t):
        return f"- [{t.priority}] {t.title} ({names.get(t.entity_id, '?')}" + (f", vence {t.due_date}" if t.due_date else "") + f") [task:{t.id}]"

    L.append(f"Tareas vencidas ({len(overdue)}):" if overdue else "Tareas vencidas: ninguna registrada.")
    L += [fmt_t(t) for t in overdue]
    L.append(f"\nVencen hoy ({len(due_today)}):" if due_today else "\nVencen hoy: ninguna registrada.")
    L += [fmt_t(t) for t in due_today]
    L.append(f"\nPróximos 7 días ({len(upcoming)}):" if upcoming else "\nPróximos 7 días: ninguna registrada.")
    L += [fmt_t(t) for t in upcoming]
    L.append(f"\nAlertas abiertas ({len(alerts)}):" if alerts else "\nAlertas abiertas: ninguna.")
    L += [f"- [{a.severity.upper()}] {a.title} ({names.get(a.entity_id, '?')}" + (f", límite {a.due_date}" if a.due_date else "") + f") [alert:{a.id}]" for a in alerts]
    L.append(f"\nPendientes de su aprobación: {len(approvals)}")
    L += [f"- {a.summary or a.action} (riesgo {a.risk}) [approval:{a.id}]" for a in approvals]
    L.append("\nFuentes no conectadas (no incluidas): correo, calendario, documentos externos, finanzas.")
    L.append("Este resumen solo refleja los registros guardados en JARVIS.")
    src = [f"task:{t.id}" for t in overdue + due_today + upcoming] + [f"alert:{a.id}" for a in alerts] + [f"approval:{a.id}" for a in approvals]
    recs = []
    if overdue:
        recs.append(f"Hay {len(overdue)} tarea(s) vencida(s): conviene reprogramar o cerrar antes de abrir nuevas.")
    if any(a.severity == "critica" for a in alerts):
        recs.append("Existen alertas críticas abiertas: atenderlas primero.")
    return AgentResult("director_ejecutivo", "\n".join(L), src, recs,
                       {"overdue": len(overdue), "today": len(due_today), "upcoming": len(upcoming),
                        "alerts": len(alerts), "approvals": len(approvals)})


def risks(db: Session, user: User, entity_id: int | None = None) -> AgentResult:
    ids = _scope(db, user, entity_id)
    alerts = sorted(db.scalars(select(Alert).where(Alert.entity_id.in_(ids), Alert.status != "cerrada")),
                    key=lambda a: SEV_ORDER.get(a.severity, 9))
    if not alerts:
        return AgentResult("analista_riesgos", "No hay riesgos/alertas registradas. Esto no implica ausencia de riesgos: solo no hay datos cargados.")
    lines = [f"- [{a.severity.upper()}|{a.status}] {a.title}. Acción sugerida: {a.suggested_action or 'sin definir'} [alert:{a.id}]" for a in alerts]
    return AgentResult("analista_riesgos", "Riesgos registrados:\n" + "\n".join(lines), [f"alert:{a.id}" for a in alerts])


def overdue_commitments(db: Session, user: User, entity_id: int | None = None) -> AgentResult:
    ids = _scope(db, user, entity_id)
    today = date.today()
    ts = list(db.scalars(select(Task).where(Task.entity_id.in_(ids), Task.status.in_(["pendiente", "en_curso"]),
                                            Task.due_date < today).order_by(Task.due_date)))
    if not ts:
        return AgentResult("director_ejecutivo", "No hay compromisos vencidos en los registros.")
    return AgentResult("director_ejecutivo", "Compromisos vencidos:\n" + "\n".join(
        f"- {t.title} (venció {t.due_date}) [task:{t.id}]" for t in ts), [f"task:{t.id}" for t in ts])


def quality_check(result: AgentResult) -> list[str]:
    """Auditor de calidad: rechaza afirmaciones sin respaldo."""
    issues = []
    if not result.text.strip():
        issues.append("Respuesta vacía")
    if result.data and not result.sources and any(v for v in result.data.values()):
        issues.append("Hay cifras sin fuentes citadas")
    return issues
