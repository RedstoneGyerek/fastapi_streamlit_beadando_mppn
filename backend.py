# 8. hét – órai változat

# Közös backend mindkét változathoz; PyCharmban közvetlenül futtatható.
# A 6. heti GET /books és POST /books végpontok, most SQLite-tárolással.
# A felület nem nyit adatbázis-kapcsolatot: felület -> API -> feldolgozás -> SQLite.

import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
import time

class Base(DeclarativeBase):
    pass

class Ugyfel(Base):
    __tablename__ = "ugyfelek"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    email: Mapped[str]
    szul: Mapped[int]

class UgyfelCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=1, max_length=100)
    szul: int = Field(gt=1930, lt=time.localtime().tm_year-18)

class UgyfelOut(UgyfelCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int

DB_PATH = Path(__file__).with_name("ugyfelek.db")
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite+pysqlite:///{DB_PATH}")
# Az engine közös, a Session viszont kérésenként külön példány.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        if session.scalar(select(Ugyfel.id).limit(1)) is None:
            session.add_all([
                Ugyfel(name="Anna", email="anna@example.com", szul=1985),
                Ugyfel(name="Béla", email="bela@example.com", szul=1998),
                Ugyfel(name="Csilla", email="csilla@example.com", szul=2001),
                Ugyfel(name="Dániel", email="daniel@example.com", szul=2005),
            ])
    yield
    engine.dispose()

app = FastAPI(title="Ügyfél API", lifespan=lifespan)

def get_session():
    with Session(engine) as session:
        yield session

def find_ugyfelek(session: Session, keresztnev: str, szul: int, limit: int) -> list[Ugyfel]:
    statement = select(Ugyfel).where((Ugyfel.keresztnev is not None & Ugyfel.name.lower().startswith(keresztnev)) & (Ugyfel.szul is not None & Ugyfel.szul == szul)).order_by(Ugyfel.id).limit(limit)
    return list(session.scalars(statement))

def save_ugyfel(session: Session, payload: UgyfelCreate) -> Ugyfel:
    ugyfel = Ugyfel(**payload.model_dump())
    with session.begin():
        session.add(ugyfel)
    session.refresh(ugyfel)
    return ugyfel

@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok", "storage": "SQLite"}

@app.get("/ugyfelek", response_model=list[UgyfelOut])
def get_ugyfelek(
    keresztnev: str = Query(default=""),
    szul: int = Query(default=0, ge=1930, le=time.localtime().tm_year-18),
    limit: int = Query(default=100, ge=1, le=100),
    session: Session = Depends(get_session),
):
    return find_ugyfelek(session, keresztnev, szul, limit)

@app.post("/ugyfelek", response_model=UgyfelOut, status_code=201)
def create_ugyfel(payload: UgyfelCreate, session: Session = Depends(get_session)):
    return save_ugyfel(session, payload)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)