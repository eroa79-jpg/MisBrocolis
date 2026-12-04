"""Registro de auditoría encadenado por hash (a prueba de alteraciones silenciosas)."""
import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuditLog

GENESIS = "0" * 64


def _digest(prev: str, ts: str, user_id, entity_id, action: str, detail: dict) -> str:
    body = json.dumps([prev, ts, user_id, entity_id, action, detail], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def log(db: Session, user_id, entity_id, action: str, detail: dict | None = None) -> AuditLog:
    detail = json.loads(json.dumps(detail or {}, default=str))
    last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).first()
    prev = last.hash if last else GENESIS
    ts = datetime.now(timezone.utc).isoformat()
    row = AuditLog(ts=ts, user_id=user_id, entity_id=entity_id, action=action, detail=detail,
                   prev_hash=prev, hash=_digest(prev, ts, user_id, entity_id, action, detail))
    db.add(row)
    db.commit()
    return row


def verify_chain(db: Session) -> dict:
    prev = GENESIS
    n = 0
    for r in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        n += 1
        if r.prev_hash != prev or r.hash != _digest(prev, r.ts, r.user_id, r.entity_id, r.action, r.detail):
            return {"ok": False, "broken_at": r.id, "checked": n}
        prev = r.hash
    return {"ok": True, "checked": n}
