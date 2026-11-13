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

class Base(DeclarativeBase):
    pass

class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    author: Mapped[str]
    year: Mapped[int]
    price: Mapped[float]

class BookCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=100)
    author: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=1900, le=2100)
    price: float = Field(default=3000.0, gt=0, allow_inf_nan=False)

class BookOut(BookCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int

DB_PATH = Path(__file__).with_name("books.db")
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite+pysqlite:///{DB_PATH}")
# Az engine közös, a Session viszont kérésenként külön példány.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        if session.scalar(select(Book.id).limit(1)) is None:
            session.add_all([
                Book(title="Python alapok", author="Anna", year=2019, price=3000),
                Book(title="Webes API-k", author="Béla", year=2021, price=4200),
                Book(title="Adatkezelés", author="Anna", year=2022, price=3900),
                Book(title="Aszinkron Python", author="Csilla", year=2024, price=5100),
                Book(title="Tesztelési minták", author="Béla", year=2020, price=3700),
                Book(title="Algoritmusok", author="Dániel", year=2015, price=2800),
            ])
    yield
    engine.dispose()

app = FastAPI(title="Könyv API", lifespan=lifespan)

def get_session():
    with Session(engine) as session:
        yield session

def find_books(session: Session, min_year: int, limit: int) -> list[Book]:
    statement = select(Book).where(Book.year >= min_year).order_by(Book.id).limit(limit)
    return list(session.scalars(statement))

def save_book(session: Session, payload: BookCreate) -> Book:
    book = Book(**payload.model_dump())
    with session.begin():
        session.add(book)
    session.refresh(book)
    return book

@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok", "storage": "SQLite"}

@app.get("/books", response_model=list[BookOut])
def get_books(
    min_year: int = Query(default=1900, ge=1900, le=2100),
    limit: int = Query(default=100, ge=1, le=100),
    session: Session = Depends(get_session),
):
    return find_books(session, min_year, limit)

@app.post("/books", response_model=BookOut, status_code=201)
def create_book(payload: BookCreate, session: Session = Depends(get_session)):
    return save_book(session, payload)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)