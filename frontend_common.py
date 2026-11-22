import os

import requests
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").strip().rstrip("/")


def error_message(error: Exception) -> str:
    if isinstance(error, requests.Timeout):
        return "Lejárt az időkorlát. Ellenőrizd a kapcsolatot és a backendet."
    if isinstance(error, requests.ConnectionError):
        return "Nem sikerült kapcsolódni. Elindult a backend.py?"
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
    response = requests.get(
        f"{base_url}/ugyfelek",
        params={"keresztnev": keresztnev, "szul": min_szul, "limit": limit},
        timeout=(3, 5),
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict)
        or not {"id", "vezeteknev", "keresztnev", "email", "szul"} <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    return rows


def create_ugyfel(base_url: str, payload: dict) -> dict:
    response = requests.post(
        f"{base_url}/ugyfelek", json=payload, timeout=(3, 5)
    )
    response.raise_for_status()
    return response.json()


def update_ugyfel(base_url: str, customer_id: int, payload: dict) -> dict:
    response = requests.put(
        f"{base_url}/ugyfelek/{customer_id}", json=payload, timeout=(3, 5)
    )
    response.raise_for_status()
    return response.json()


def delete_ugyfel(base_url: str, customer_id: int) -> dict:
    response = requests.delete(
        f"{base_url}/ugyfelek/{customer_id}", timeout=(3, 5)
    )
    response.raise_for_status()
    return response.json()
