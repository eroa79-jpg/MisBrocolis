from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_Session = None


def configure(url: str | None = None):
    global _engine, _Session
    url = url or get_settings().database_url
    kw = {}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url == "sqlite://":
            kw["poolclass"] = StaticPool
    _engine = create_engine(url, **kw)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    from . import models  # noqa: F401  (registra tablas)
    Base.metadata.create_all(_engine)
    return _engine


def get_db():
    if _Session is None:
        configure()
    db = _Session()
    try:
        yield db
    finally:
        db.close()


def session():
    if _Session is None:
        configure()
    return _Session()
