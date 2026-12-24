from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


_url = settings().db_url
engine = create_engine(_url, pool_pre_ping=True, **({"connect_args": {"check_same_thread": False, "timeout": 30}} if _url.startswith("sqlite") else {}))

if _url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        for p in ("journal_mode=WAL", "foreign_keys=ON", "busy_timeout=30000", "synchronous=NORMAL"):
            conn.execute(f"PRAGMA {p}")

Session = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with Session() as s:
        yield s


@contextmanager
def tx():
    with Session() as s, s.begin():
        yield s
