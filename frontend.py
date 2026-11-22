import json
import os
from pathlib import Path
import httpx
import pandas as pd
import requests
import streamlit as st
import time

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").strip().rstrip("/")
SNAPSHOT = Path(__file__).with_name("snapshot.json")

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
def load_ugyfelek(base_url: str, keresztnev: str, limit: int) -> list[dict]:
    response = requests.get(
        f"{base_url}/ugyfelek", params={"keresztnev": keresztnev, "szul": szul, "limit": limit},
        timeout=(3, 5)
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not {"id", "vezeteknev", "keresztnev", "email", "szul"} <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    return rows

def create_ugyfel(base_url: str, payload: dict) -> dict:
    response = requests.post(f"{base_url}/ugyfelek", json=payload, timeout=(3, 5))
    response.raise_for_status()
    return response.json()

@st.cache_resource
def get_client(base_url: str) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=5.0)

st.title("Ügyfelek")
st.write("Felület -> API -> feldolgozás -> adatbázis")

st.session_state.setdefault("created_count", 0)
notice = st.session_state.pop("notice", None)
if notice:
    st.success(notice)

if st.button("Kapcsolat ellenőrzése", key="health"):
    try:
        response = get_client(API_URL).get("/")
        response.raise_for_status()
        st.write(response.json())
    except (httpx.HTTPError, ValueError) as error:
        st.error(f"A kapcsolatellenőrzés nem sikerült: {error}")

st.subheader("Új ügyfél hozzáadása")
with st.form("new_ugyfel"):
    vezeteknev = st.text_input("Vezetéknév", key="vezeteknev")
    keresztnev = st.text_input("Keresztnév", key="keresztnev")
    email = st.text_input("Email", key="email")
    szul = st.number_input("Születési év", min_value=1930, max_value=time.localtime().tm_year-18, step=1, key="szul")
    submitted = st.form_submit_button("Létrehozás")

if submitted:
    if not vezeteknev.strip() or not keresztnev.strip() or not email.strip():
        st.warning("A vezetéknév, keresztnév és az emailt is add meg!")
    else:
        try:
            saved = create_ugyfel(API_URL, {
                "vezeteknev": vezeteknev.strip(),
                "keresztnev": keresztnev.strip(),
                "email": email.strip(),
                "szul": szul
            })
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            st.session_state["created_count"] += 1
            st.session_state["notice"] = f"Mentve, azonosító: {saved['id']}"
            load_ugyfelek.clear()
            st.rerun()

st.write("Mentések ebben a munkamenetben:", st.session_state["created_count"])
min_szul = st.number_input("Legkorábbi születési év", key="min_szul", step=1, min_value=1930, max_value=time.localtime().tm_year-18)
limit = st.selectbox("Betöltési korlát", [10, 25, 50, 100], index=3, key="limit")
keresett_keresztnev = st.text_input("Keresett keresztnév", key="ker_keresztnev")
if st.button("Lista frissítése", key="refresh"):
    st.cache_data.clear()

try:
    with st.spinner("Adatok betöltése..."):
        ugyfelek = load_ugyfelek(API_URL, keresett_keresztnev, limit)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()

st.metric("Betöltött ügyfelek", len(ugyfelek))
if not ugyfelek:
    st.info("Nincs találat a szűrésre.")
else:
    frame = pd.DataFrame(ugyfelek)
    st.dataframe(frame, hide_index=True)
    st.metric("Ügyfelek", frame["keresztnev"].nunique())

    per_name = frame.groupby("keresztnev").size().sort_values(ascending=False)
    st.write("Ügyfelek keresztnév szerint")
    st.bar_chart(per_name)

    per_szulev = frame.groupby("szul").size().sort_index()
    all_years = range(int(per_szulev.index.min()), int(per_szulev.index.max()) + 1)
    per_szulev = per_szulev.reindex(all_years, fill_value=0)
    st.write("Ügyfelek születési évenként")
    st.line_chart(per_szulev)

with st.expander("Legutóbbi mentés"):
    if SNAPSHOT.exists():
        try:
            snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
            st.write("Mentés ideje (UTC):", snapshot["updated_at"])
            st.dataframe(snapshot["recent"], hide_index=True)
        except (OSError, ValueError, KeyError, TypeError) as error:
            st.warning(f"A mentés nem olvasható: {error}")
    else:
        st.info("Előbb futtasd az automatizalas.py fájlt.")