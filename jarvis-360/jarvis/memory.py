import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import Memory, User
from .permissions import allowed_entity_ids


def _visible(db: Session, user: User):
    ids = allowed_entity_ids(db, user)
    return select(Memory).where(or_(Memory.entity_id.in_(ids), (Memory.entity_id.is_(None)) & (Memory.owner_id == user.id)))


def search(db: Session, user: User, query: str, entity_id: int | None = None, limit: int = 10) -> list[Memory]:
    """Búsqueda por palabras clave con puntaje. La búsqueda semántica (pgvector) está pendiente."""
    q = _visible(db, user)
    if entity_id is not None:
        q = q.where(Memory.entity_id == entity_id)
    terms = [t for t in re.findall(r"\w{3,}", query.lower())]
    scored = []
    for m in db.scalars(q):
        text = m.content.lower()
        score = sum(text.count(t) for t in terms) if terms else 1
        if score:
            scored.append((score, m))
    scored.sort(key=lambda x: (-x[0], -x[1].id))
    return [m for _, m in scored[:limit]]
