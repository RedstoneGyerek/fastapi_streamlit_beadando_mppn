import os
import secrets
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from flask import Flask, current_app, jsonify, request, session
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from swagger_ui import api_doc
from werkzeug.security import check_password_hash, generate_password_hash


# sqlalchemy base model létrehozása
class Base(DeclarativeBase):
    pass


# ügyfél model létrehozása a base model leszármazottjaként
class Ugyfel(Base):
    __tablename__ = "ugyfelek"

    id: Mapped[int] = mapped_column(primary_key=True)
    vezeteknev: Mapped[str]
    keresztnev: Mapped[str]
    email: Mapped[str]
    szul: Mapped[int]


# felhasználói modell -||-
class Felhasznalo(Base):
    __tablename__ = "felhasznalok"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True, index=True)
    password_hash: Mapped[str]


# ab url beállítása
DB_PATH = Path(__file__).with_name("ugyfelek.db")
DEFAULT_DATABASE_URL = os.environ.get(
    "DATABASE_URL", f"sqlite+pysqlite:///{DB_PATH}"
)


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

    result: dict[str, Any] = {}
    for field in ("vezeteknev", "keresztnev", "email"):
        value = payload[field]
        if not isinstance(value, str):
            return None, f"A(z) {field} mezőnek szövegnek kell lennie."
        value = value.strip()
        if not value or len(value) > 100:
            return None, f"A(z) {field} mező hossza 1 és 100 karakter között legyen."
        result[field] = value

    birth_year = payload["szul"]
    if (
        type(birth_year) is not int
        or birth_year <= 1930
        or birth_year >= time.localtime().tm_year - 18
    ):
        return (
            None,
            "A szul mezőnek 1930-nál nagyobb és a 18 éves korhatárnál kisebb évnek kell lennie.",
        )
    result["szul"] = birth_year
    return result, None


# linkek létrehozása a HATEOAS-hoz
def _link(href: str, method: str | None = None) -> dict[str, str]:
    link = {"href": href}
    if method:
        link["method"] = method
    return link


# ügyfél dictionary-vé alakítása a HATEOAS-hoz
def _customer_dict(customer: Ugyfel) -> dict[str, Any]:
    return {
        "id": customer.id,
        "vezeteknev": customer.vezeteknev,
        "keresztnev": customer.keresztnev,
        "email": customer.email,
        "szul": customer.szul,
        "_links": {
            "self": _link(f"/ugyfelek/{customer.id}"),
            "collection": _link("/ugyfelek"),
            "update": _link(f"/ugyfelek/{customer.id}", "PUT"),
            "delete": _link(f"/ugyfelek/{customer.id}", "DELETE"),
        },
    }


# felhasználó -||-
def _user_dict(user_id: int, username: str) -> dict[str, Any]:
    return {
        "id": user_id,
        "username": username,
        "_links": {
            "self": _link(f"/users/{user_id}"),
            "sessions": _link("/sessions", "POST"),
        },
    }


# session -||-
def _session_dict(user_id: int, username: str) -> dict[str, Any]:
    return {
        "id": "current",
        "username": username,
        "_links": {
            "self": _link("/sessions/current"),
            "user": _link(f"/users/{user_id}"),
            "logout": _link("/sessions/current", "DELETE"),
        },
    }


# session ellenőrzése
def _login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any):
        if session.get("user_id") is None:
            return _error("Bejelentkezés szükséges.", 401)
        return view(*args, **kwargs)

    return wrapped


# flask app létrehozása
def create_app(
    database_url: str = DEFAULT_DATABASE_URL, secret_key: str | None = None
) -> Flask:
    app = Flask(__name__)

    # session cuccok
    app.secret_key = (
        secret_key or os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
    )
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    # ab csatlakoztatása
    connect_args = (
        {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    )
    engine = create_engine(database_url, connect_args=connect_args)
    app.config["DATABASE_ENGINE"] = engine

    # alapadatok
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

    # endpointok

    @app.get("/")
    def root():
        links = {
            "self": _link("/"),
            "customers": _link("/ugyfelek"),
            "users": _link("/users", "POST"),
            "sessions": _link("/sessions", "POST"),
        }
        user_id = session.get("user_id")
        if user_id is not None:
            links["current-session"] = _link("/sessions/current")
            links["logout"] = _link("/sessions/current", "DELETE")
            links["current-user"] = _link(f"/users/{user_id}")
        return jsonify({"status": "ok", "storage": "SQLite", "_links": links})

    @app.post("/users")
    def create_user():
        payload = _json_object()
        if payload is None or set(payload) != {"username", "password"}:
            return _error("A username és password mezők kötelezők.", 400)

        username = payload["username"]
        password = payload["password"]
        if not isinstance(username, str) or not isinstance(password, str):
            return _error("A username és password mezők szövegek legyenek.", 400)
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
        if payload is None or set(payload) != {"username", "password"}:
            return _error("A username és password mezők kötelezők.", 400)

        username = payload["username"]
        password = payload["password"]
        if not isinstance(username, str) or not isinstance(password, str):
            return _error("A username és password mezők szövegek legyenek.", 400)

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
        return response

    @app.put("/ugyfelek/<int:customer_id>")
    @_login_required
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
        return jsonify(result)

    @app.delete("/ugyfelek/<int:customer_id>")
    @_login_required
    def delete_ugyfel(customer_id: int):
        engine = current_app.config["DATABASE_ENGINE"]
        with Session(engine) as db, db.begin():
            customer = db.get(Ugyfel, customer_id)
            if customer is None:
                return _error("Ügyfél nem található.", 404)
            db.delete(customer)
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
    app.run(host="127.0.0.1", port=8001)
