import logging
import os
import secrets
import time
from functools import wraps
from pathlib import Path
from threading import Lock, Timer
from typing import Any, Callable

from dotenv import load_dotenv
from flask import Flask, current_app, jsonify, request, session
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from swagger_ui import api_doc
from werkzeug.security import check_password_hash, generate_password_hash

from feldolgozas import find_duplicate_emails

load_dotenv()
logger = logging.getLogger(__name__)

# sqlalchemy base model létrehozása
class Base(DeclarativeBase):
    pass


class CustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    vezeteknev: str = Field(min_length=1, max_length=100)
    keresztnev: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=1, max_length=100)
    szul: int = Field(gt=1930, lt=time.localtime().tm_year - 18)


class CredentialsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    username: str
    password: str


class LinkResponse(BaseModel):
    href: str
    method: str | None = None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    vezeteknev: str
    keresztnev: str
    email: str
    szul: int
    links: dict[str, LinkResponse] = Field(alias="_links")


class UserResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    username: str
    links: dict[str, LinkResponse] = Field(alias="_links")


class SessionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    username: str
    links: dict[str, LinkResponse] = Field(alias="_links")


class DuplicateEmailResponse(BaseModel):
    email: str
    count: int
    customer_ids: list[int]


class Ugyfel(Base):
    __tablename__ = "ugyfelek"

    id: Mapped[int] = mapped_column(primary_key=True)
    vezeteknev: Mapped[str]
    keresztnev: Mapped[str]
    email: Mapped[str]
    szul: Mapped[int]


class Felhasznalo(Base):
    __tablename__ = "felhasznalok"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True, index=True)
    password_hash: Mapped[str]


# ab url beállítása
DB_PATH = Path(__file__).with_name("ugyfelek.db")
DEFAULT_DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite+pysqlite:///{DB_PATH}")


# error jsonify
def _error(detail: str, status_code: int):
    return jsonify({"detail": detail}), status_code


# json object lekérése a requestből
def _json_object() -> dict[str, Any] | None:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else None


# új ügyfél validálása
def _validate_customer(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    required = {"vezeteknev", "keresztnev", "email", "szul"}
    if set(payload) != required:
        return None, "A vezeteknev, keresztnev, email és szul mezők kötelezők."

    try:
        customer = CustomerInput.model_validate(payload)
    except ValidationError as error:
        issue = error.errors()[0]
        field = str(issue["loc"][0])
        return None, f"A(z) {field} mező érvénytelen: {issue['msg']}"
    return customer.model_dump(), None


# linkek létrehozása a HATEOAS-hoz
def _link(href: str, method: str | None = None) -> dict[str, str]:
    link = {"href": href}
    if method:
        link["method"] = method
    return link


# ügyfél dictionary-vé alakítása a HATEOAS-hoz
def _customer_dict(customer: Ugyfel) -> dict[str, Any]:
    result = CustomerResponse(
        id=customer.id,
        vezeteknev=customer.vezeteknev,
        keresztnev=customer.keresztnev,
        email=customer.email,
        szul=customer.szul,
        _links={
            "self": _link(f"/ugyfelek/{customer.id}"),
            "collection": _link("/ugyfelek"),
            "update": _link(f"/ugyfelek/{customer.id}", "PUT"),
            "delete": _link(f"/ugyfelek/{customer.id}", "DELETE"),
        },
    )
    return result.model_dump(by_alias=True, exclude_none=True)


# felhasználó -||-
def _user_dict(user_id: int, username: str) -> dict[str, Any]:
    result = UserResponse(
        id=user_id,
        username=username,
        _links={
            "self": _link(f"/users/{user_id}"),
            "sessions": _link("/sessions", "POST"),
        },
    )
    return result.model_dump(by_alias=True, exclude_none=True)


# session -||-
def _session_dict(user_id: int, username: str) -> dict[str, Any]:
    result = SessionResponse(
        id="current",
        username=username,
        _links={
            "self": _link("/sessions/current"),
            "user": _link(f"/users/{user_id}"),
            "logout": _link("/sessions/current", "DELETE"),
        },
    )
    return result.model_dump(by_alias=True, exclude_none=True)


# session ellenőrzése
def _login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any):
        if session.get("user_id") is None:
            return _error("Bejelentkezés szükséges.", 401)
        return view(*args, **kwargs)

    return wrapped


SNAPSHOT_LOCK_TIMEOUT_SECONDS = 300
SNAPSHOT_LOCK_ACQUIRE_TIMEOUT_SECONDS = 1


# flask app létrehozása
def create_app(
    database_url: str = DEFAULT_DATABASE_URL, secret_key: str | None = None
) -> Flask:
    app = Flask(__name__)

    # session cuccok
    app.secret_key = (
        secret_key
        or os.environ.get("SESSION_SECRET_KEY")
        or os.environ.get("FLASK_SECRET_KEY")
        or secrets.token_hex(32)
    )
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("SESSION_COOKIE_SECURE", "false").casefold() == "true"
    )

    # ab csatlakoztatása
    connect_args = (
        {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    )
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
    app.config["DATABASE_ENGINE"] = engine
    app.config["DATABASE_INITIALIZED"] = False
    app.config["SNAPSHOT_CONTROL_TOKEN"] = os.environ.get(
        "SNAPSHOT_CONTROL_TOKEN"
    )
    database_init_lock = Lock()
    database_write_lock = Lock()
    snapshot_state_lock = Lock()
    active_snapshot_lock_id: str | None = None
    snapshot_lock_timer: Timer | None = None

    def database_write_locked(view: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view)
        def wrapped(*args: Any, **kwargs: Any):
            with database_write_lock:
                return view(*args, **kwargs)

        return wrapped

    def release_snapshot_lock(lock_id: str) -> bool:
        nonlocal active_snapshot_lock_id, snapshot_lock_timer
        with snapshot_state_lock:
            if active_snapshot_lock_id is None or not secrets.compare_digest(
                active_snapshot_lock_id, lock_id
            ):
                return False
            active_snapshot_lock_id = None
            if snapshot_lock_timer is not None:
                snapshot_lock_timer.cancel()
                snapshot_lock_timer = None
            database_write_lock.release()
            return True

    def expire_snapshot_lock(lock_id: str) -> None:
        if release_snapshot_lock(lock_id):
            logger.warning("A snapshot írási zárja lejárat miatt feloldódott.")

    def snapshot_control_authorized() -> bool:
        expected_token = app.config.get("SNAPSHOT_CONTROL_TOKEN")
        supplied_token = request.headers.get("X-Snapshot-Control-Token", "")
        return bool(
            isinstance(expected_token, str)
            and expected_token
            and secrets.compare_digest(supplied_token, expected_token)
        )

    @app.before_request
    def initialize_database() -> None:
        if app.config["DATABASE_INITIALIZED"]:
            return
        with database_init_lock:
            if app.config["DATABASE_INITIALIZED"]:
                return
            Base.metadata.create_all(engine)
            with Session(engine) as db, db.begin():
                if db.scalar(select(Ugyfel.id).limit(1)) is None:
                    db.add_all(
                        [
                            Ugyfel(
                                vezeteknev="Kovács",
                                keresztnev="Anna",
                                email="anna@example.com",
                                szul=1985,
                            ),
                            Ugyfel(
                                vezeteknev="Szabó",
                                keresztnev="Béla",
                                email="bela@example.com",
                                szul=1998,
                            ),
                            Ugyfel(
                                vezeteknev="Nagy",
                                keresztnev="Csilla",
                                email="csilla@example.com",
                                szul=2001,
                            ),
                            Ugyfel(
                                vezeteknev="Tóth",
                                keresztnev="Dániel",
                                email="daniel@example.com",
                                szul=2005,
                            ),
                        ]
                    )
            app.config["DATABASE_INITIALIZED"] = True

    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(_exception: SQLAlchemyError):
        logger.error(
            "Adatbázis-művelet sikertelen (%s).",
            type(_exception).__name__,
        )
        return _error("Az adatbázis-művelet átmenetileg nem sikerült.", 503)

    @app.post("/maintenance/snapshot-lock")
    def begin_snapshot_lock():
        if not app.config.get("SNAPSHOT_CONTROL_TOKEN"):
            return _error("A snapshot vezérlőkulcs nincs beállítva.", 503)
        if not snapshot_control_authorized():
            return _error("Érvénytelen snapshot vezérlőkulcs.", 403)

        if not database_write_lock.acquire(
            timeout=SNAPSHOT_LOCK_ACQUIRE_TIMEOUT_SECONDS
        ):
            return _error("Az adatbázis éppen írás vagy snapshot alatt áll.", 409)
        nonlocal active_snapshot_lock_id, snapshot_lock_timer
        lock_id = secrets.token_urlsafe(32)
        with snapshot_state_lock:
            active_snapshot_lock_id = lock_id
            snapshot_lock_timer = Timer(
                SNAPSHOT_LOCK_TIMEOUT_SECONDS,
                expire_snapshot_lock,
                args=(lock_id,),
            )
            snapshot_lock_timer.daemon = True
            snapshot_lock_timer.start()
        return jsonify(
            {
                "lock_id": lock_id,
                "expires_in": SNAPSHOT_LOCK_TIMEOUT_SECONDS,
            }
        )

    @app.delete("/maintenance/snapshot-lock")
    def end_snapshot_lock():
        if not app.config.get("SNAPSHOT_CONTROL_TOKEN"):
            return _error("A snapshot vezérlőkulcs nincs beállítva.", 503)
        if not snapshot_control_authorized():
            return _error("Érvénytelen snapshot vezérlőkulcs.", 403)

        payload = _json_object()
        lock_id = payload.get("lock_id") if payload is not None else None
        if not isinstance(lock_id, str):
            return _error("A lock_id mező kötelező.", 400)
        if not release_snapshot_lock(lock_id):
            return _error("A snapshot írási zár nem található vagy lejárt.", 409)
        return "", 204

    # endpointok

    @app.get("/")
    def root():
        links = {
            "self": _link("/"),
            "customers": _link("/ugyfelek"),
            "duplicate-emails": _link("/ugyfelek/duplikatumok"),
            "health": _link("/health"),
            "users": _link("/users", "POST"),
            "sessions": _link("/sessions", "POST"),
        }
        user_id = session.get("user_id")
        if user_id is not None:
            links["current-session"] = _link("/sessions/current")
            links["logout"] = _link("/sessions/current", "DELETE")
            links["current-user"] = _link(f"/users/{user_id}")
        return jsonify(
            {
                "status": "ok",
                "storage": engine.dialect.name,
                "_links": links,
            }
        )

    @app.get("/health")
    def health():
        with Session(engine) as db:
            db.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": engine.dialect.name})

    @app.post("/users")
    @database_write_locked
    def create_user():
        payload = _json_object()
        if payload is None:
            return _error("A username és password mezők kötelezők.", 400)
        try:
            credentials = CredentialsInput.model_validate(payload)
        except ValidationError:
            return _error("A username és password mezők kötelező szövegek.", 400)
        username = credentials.username
        password = credentials.password
        username = username.strip().casefold()
        if not 3 <= len(username) <= 80:
            return _error("A felhasználónév hossza 3 és 80 karakter között legyen.", 400)
        if not 8 <= len(password) <= 128:
            return _error("A jelszó hossza 8 és 128 karakter között legyen.", 400)

        engine = current_app.config["DATABASE_ENGINE"]
        try:
            with Session(engine) as db, db.begin():
                user = Felhasznalo(
                    username=username,
                    password_hash=generate_password_hash(password),
                )
                db.add(user)
                db.flush()
                user_id = user.id
        except IntegrityError:
            return _error("Ez a felhasználónév már foglalt.", 409)

        logger.info("Felhasználói fiók létrejött: id=%s", user_id)
        response = jsonify(_user_dict(user_id, username))
        response.status_code = 201
        response.headers["Location"] = f"/users/{user_id}"
        return response

    @app.get("/users/<int:user_id>")
    @_login_required
    def get_user(user_id: int):
        if session.get("user_id") != user_id:
            return _error("Felhasználó nem található.", 404)

        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db:
            user = db.get(Felhasznalo, user_id)
            if user is None:
                return _error("Felhasználó nem található.", 404)
            result = _user_dict(user.id, user.username)
        return jsonify(result)

    @app.post("/sessions")
    def create_session():
        payload = _json_object()
        if payload is None:
            return _error("A username és password mezők kötelezők.", 400)
        try:
            credentials = CredentialsInput.model_validate(payload)
        except ValidationError:
            return _error("A username és password mezők kötelező szövegek.", 400)
        username = credentials.username
        password = credentials.password

        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db:
            user = db.scalar(
                select(Felhasznalo).where(
                    Felhasznalo.username == username.strip().casefold()
                )
            )
            if user is None or not check_password_hash(user.password_hash, password):
                return _error("Hibás felhasználónév vagy jelszó.", 401)
            user_id = user.id
            normalized_username = user.username

        session.clear()
        session["user_id"] = user_id
        session["username"] = normalized_username
        logger.info("Sikeres bejelentkezés: user_id=%s", user_id)
        response = jsonify(_session_dict(user_id, normalized_username))
        response.status_code = 201
        response.headers["Location"] = "/sessions/current"
        return response

    @app.get("/sessions/current")
    @_login_required
    def get_current_session():
        return jsonify(
            _session_dict(session["user_id"], session["username"])
        )

    @app.delete("/sessions/current")
    def delete_current_session():
        session.clear()
        return "", 204

    @app.get("/ugyfelek")
    def get_ugyfelek():
        keresztnev = request.args.get("keresztnev", "")
        try:
            birth_year = int(request.args.get("szul", "0"))
            limit = int(request.args.get("limit", "100"))
        except ValueError:
            return _error("A szul és limit paraméterek egész számok legyenek.", 400)

        if birth_year != 0 and not 1930 <= birth_year <= time.localtime().tm_year - 18:
            return _error("A szul értéke 1930 és a 18 éves korhatár között legyen.", 400)
        if not 1 <= limit <= 100:
            return _error("A limit értéke 1 és 100 között legyen.", 400)

        statement = select(Ugyfel)
        if keresztnev:
            statement = statement.where(
                Ugyfel.keresztnev.startswith(keresztnev, autoescape=True)
            )
        if birth_year:
            statement = statement.where(Ugyfel.szul >= birth_year)
        statement = statement.order_by(Ugyfel.id).limit(limit)

        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db:
            customers = db.scalars(statement)
            return jsonify([_customer_dict(customer) for customer in customers])

    @app.get("/ugyfelek/duplikatumok")
    def get_duplicate_emails():
        with Session(engine) as db:
            customers = db.scalars(select(Ugyfel).order_by(Ugyfel.id))
            groups = find_duplicate_emails(
                {"id": customer.id, "email": customer.email}
                for customer in customers
            )
        return jsonify(
            [
                DuplicateEmailResponse.model_validate(group).model_dump()
                for group in groups
            ]
        )

    @app.get("/ugyfelek/<int:customer_id>")
    def get_ugyfel(customer_id: int):
        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db:
            customer = db.get(Ugyfel, customer_id)
            if customer is None:
                return _error("Ügyfél nem található.", 404)
            result = _customer_dict(customer)
        return jsonify(result)

    @app.post("/ugyfelek")
    @_login_required
    @database_write_locked
    def create_ugyfel():
        payload = _json_object()
        if payload is None:
            return _error("Érvényes JSON objektum szükséges.", 400)
        customer_data, validation_error = _validate_customer(payload)
        if validation_error:
            return _error(validation_error, 422)

        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db, db.begin():
            customer = Ugyfel(**customer_data)
            db.add(customer)
            db.flush()
            result = _customer_dict(customer)
            customer_id = customer.id
        response = jsonify(result)
        response.status_code = 201
        response.headers["Location"] = f"/ugyfelek/{customer_id}"
        logger.info("Ügyfél létrejött: id=%s", customer_id)
        return response

    @app.put("/ugyfelek/<int:customer_id>")
    @_login_required
    @database_write_locked
    def update_ugyfel(customer_id: int):
        payload = _json_object()
        if payload is None:
            return _error("Érvényes JSON objektum szükséges.", 400)
        customer_data, validation_error = _validate_customer(payload)
        if validation_error:
            return _error(validation_error, 422)

        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db, db.begin():
            customer = db.get(Ugyfel, customer_id)
            if customer is None:
                return _error("Ügyfél nem található.", 404)
            for field, value in customer_data.items():
                setattr(customer, field, value)
            db.flush()
            result = _customer_dict(customer)
        logger.info("Ügyfél módosult: id=%s", customer_id)
        return jsonify(result)

    @app.delete("/ugyfelek/<int:customer_id>")
    @_login_required
    @database_write_locked
    def delete_ugyfel(customer_id: int):
        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db, db.begin():
            customer = db.get(Ugyfel, customer_id)
            if customer is None:
                return _error("Ügyfél nem található.", 404)
            db.delete(customer)
        logger.info("Ügyfél törölve: id=%s", customer_id)
        return "", 204

    api_doc(
        app,
        config_path=Path(__file__).with_name("openapi.yaml"),
        url_prefix="/docs",
        title="Ügyfél API dokumentáció",
    )

    return app


app = create_app()


if __name__ == "__main__":
    load_dotenv()
    PORT = os.environ.get("PORT", "8001").strip().rstrip("/")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", PORT)),
    )
