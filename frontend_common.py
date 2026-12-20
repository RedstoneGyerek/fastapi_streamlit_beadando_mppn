import os
from urllib.parse import urljoin

from dotenv import load_dotenv
import requests
import streamlit as st

load_dotenv()
API_URL = os.environ.get("API_URL", "http://127.0.0.1:8001").strip().rstrip("/")
print("frontend elindult; API_URL:", API_URL)


def get_api_session() -> requests.Session:
    if "api_session" not in st.session_state:
        st.session_state["api_session"] = requests.Session()
    return st.session_state["api_session"]


def _resolve_link(base_url: str, links: object, relation: str) -> str:
    if not isinstance(links, dict):
        raise ValueError("A backend válaszából hiányoznak a HATEOAS-hivatkozások.")
    link = links.get(relation)
    if not isinstance(link, dict) or not isinstance(link.get("href"), str):
        raise ValueError(f"A backend válaszából hiányzik a(z) {relation} hivatkozás.")
    return urljoin(f"{base_url}/", link["href"])


def _root_links(
    base_url: str, client: requests.Session | None = None
) -> dict:
    get = client.get if client is not None else requests.get
    response = get(f"{base_url}/", timeout=(3, 5))
    response.raise_for_status()
    resource = response.json()
    if not isinstance(resource, dict) or not isinstance(
        resource.get("_links"), dict
    ):
        raise ValueError("A backend nem küldött HATEOAS-hivatkozásokat.")
    return resource["_links"]


def _raise_for_status(response: requests.Response) -> None:
    if response.status_code == 401:
        st.session_state.pop("authenticated_username", None)
        st.session_state.pop("authenticated_session", None)
    response.raise_for_status()


def error_message(error: Exception) -> str:
    if isinstance(error, requests.Timeout):
        return "Lejárt az időkorlát. Ellenőrizd a kapcsolatot és a backendet."
    if isinstance(error, requests.ConnectionError):
        return "Nem sikerült kapcsolódni. Elindult a backend_flask.py?"
    if isinstance(error, requests.HTTPError) and error.response is not None:
        response = error.response
        try:
            detail = response.json().get("detail", response.reason)
            if isinstance(detail, list):
                detail = "; ".join(
                    f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in detail
                )
        except (ValueError, AttributeError, KeyError, TypeError):
            detail = response.reason
        return f"HTTP {response.status_code}: {detail}"
    return str(error)


@st.cache_data(ttl=30, max_entries=20, show_spinner=False)
def load_ugyfelek(
    base_url: str, keresztnev: str, min_szul: int, limit: int
) -> list[dict]:
    root_links = _root_links(base_url)
    collection_url = _resolve_link(base_url, root_links, "customers")
    response = requests.get(
        collection_url,
        params={"keresztnev": keresztnev, "szul": min_szul, "limit": limit},
        timeout=(3, 5),
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict)
        or not {"id", "vezeteknev", "keresztnev", "email", "szul"} <= row.keys()
        or not isinstance(row.get("_links"), dict)
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    return rows


@st.cache_data(ttl=30, max_entries=20, show_spinner=False)
def load_duplicate_emails(base_url: str) -> list[dict]:
    root_links = _root_links(base_url)
    duplicates_url = _resolve_link(base_url, root_links, "duplicate-emails")
    response = requests.get(duplicates_url, timeout=(3, 5))
    response.raise_for_status()
    groups = response.json()
    if not isinstance(groups, list) or any(
        not isinstance(group, dict)
        or not isinstance(group.get("email"), str)
        or not isinstance(group.get("count"), int)
        or not isinstance(group.get("customer_ids"), list)
        for group in groups
    ):
        raise ValueError("A backend nem a várt duplikált email-listát küldte.")
    return groups


def create_ugyfel(base_url: str, payload: dict) -> dict:
    client = get_api_session()
    collection_url = _resolve_link(
        base_url, _root_links(base_url, client), "create-customer"
    )
    response = client.post(collection_url, json=payload, timeout=(3, 5))
    _raise_for_status(response)
    return response.json()


def update_ugyfel(base_url: str, customer: dict, payload: dict) -> dict:
    update_url = _resolve_link(base_url, customer.get("_links"), "update")
    response = get_api_session().put(update_url, json=payload, timeout=(3, 5))
    _raise_for_status(response)
    return response.json()


def delete_ugyfel(base_url: str, customer: dict) -> None:
    delete_url = _resolve_link(base_url, customer.get("_links"), "delete")
    response = get_api_session().delete(delete_url, timeout=(3, 5))
    _raise_for_status(response)


def register_user(base_url: str, username: str, password: str) -> dict:
    client = get_api_session()
    users_url = _resolve_link(base_url, _root_links(base_url, client), "users")
    response = client.post(
        users_url, json={"username": username, "password": password}, timeout=(3, 5)
    )
    response.raise_for_status()
    return response.json()


def login_user(base_url: str, username: str, password: str) -> dict:
    client = get_api_session()
    sessions_url = _resolve_link(base_url, _root_links(base_url, client), "sessions")
    response = client.post(
        sessions_url,
        json={"username": username, "password": password},
        timeout=(3, 5),
    )
    response.raise_for_status()
    return response.json()


def logout_user(base_url: str, session_resource: dict) -> None:
    logout_url = _resolve_link(
        base_url, session_resource.get("_links"), "logout"
    )
    response = get_api_session().delete(logout_url, timeout=(3, 5))
    response.raise_for_status()


def require_login() -> bool:
    if st.session_state.get("authenticated_username"):
        return True

    st.warning("Ehhez a művelethez be kell jelentkezned.")
    st.info("A Bejelentkezés és Regisztráció oldalt az oldalsávban találod.")
    return False
