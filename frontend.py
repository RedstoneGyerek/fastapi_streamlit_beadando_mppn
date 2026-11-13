# 8. hét – kibővített változat

# Indítás ebből a mappából: streamlit run app.py
# PyCharm Run Configuration: Module name = streamlit; Parameters = run app.py.
# A közös backend.py külön folyamatban maradjon futásban.
# Az API_URL környezeti változóval másik szerver is használható.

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
            # A FastAPI 422-es válaszában a detail mező hibák listája lehet.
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
    # A kulcsot a függvény kódja és argumentumai adják: a szűrések nem keverednek.
    # A cache_data minden hívónak saját adatmásolatot ad; itt közös, nyilvános lista van.
    # Felhasználófüggő adatot nem szabad azonos cache-kulcs alatt másoknak visszaadni.
    response = requests.get(
        f"{base_url}/ugyfelek", params={"keresztnev": keresztnev, "szul": szul, "limit": limit},
        timeout=(3, 5),  # Kapcsolódási és olvasási időkorlát, nem teljes futásidő.
    )
    # A sikeres JSON-feldolgozás nem bizonyítja a HTTP-kérés sikerét.
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not {"id", "name", "email", "szul"} <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt ügyfél listát küldte.")
    return rows

def create_ugyfel(base_url: str, payload: dict) -> dict:
    # A json= elkészíti a JSON-kéréstörzset és a megfelelő Content-Type fejlécet.
    # Író műveletet nem cache-elünk. A validálás végső helye továbbra is a backend.
    response = requests.post(f"{base_url}/ugyfelek", json=payload, timeout=(3, 5))
    response.raise_for_status()
    return response.json()

@st.cache_resource
def get_client(base_url: str) -> httpx.Client:
    # A cache_resource ugyanazt az objektumot adja vissza, nem másolatot.
    # A kliens újrahasználja a HTTP-kapcsolatokat; itt a kapcsolatellenőrzéshez kell.
    # Az alapértelmezett cache közös a munkamenetek között, ezért szálbiztos erőforrás kell.
    # A szinkron httpx.Client megosztható szálak között; ne módosítsuk közös beállításait.
    # Felhasználónkénti cookie vagy token ne kerüljön ebbe a közös kliensbe.
    return httpx.Client(base_url=base_url, timeout=5.0)

st.title("Ügyfelek")
st.write("Felület -> API -> feldolgozás -> adatbázis")
# A requests-hívás a Streamlit szerverén fut, nem közvetlenül a böngészőben.

# A session_state a munkamenet újrafutásai között őriz adatot, nem tartós adatbázis.
# A böngésző újratöltése/új kapcsolata megszüntetheti ezt az állapotot.
st.session_state.setdefault("created_count", 0)
notice = st.session_state.pop("notice", None)
if notice:
    st.success(notice)

# A key a widget állandó azonosítója; az értéke a session_state[key]-ben is elérhető.
if st.button("Kapcsolat ellenőrzése", key="health"):
    try:
        response = get_client(API_URL).get("/")
        response.raise_for_status()
        st.write(response.json())
    except (httpx.HTTPError, ValueError) as error:
        st.error(f"A kapcsolatellenőrzés nem sikerült: {error}")

st.subheader("Új ügyfél hozzáadása")
# A form együtt küldi el a mezőket, nem futtat újra minden mezőváltozásra.
with st.form("new_ugyfel"):
    name = st.text_input("Név", key="name")
    email = st.text_input("Email", key="email")
    szul = st.number_input("Születési év", min_value=1930, max_value=time.localtime().tm_year-18, value=time.localtime().tm_year, step=1, key="szul")
    submitted = st.form_submit_button("Létrehozás")

if submitted:
    if not name.strip() or not email.strip():
        st.warning("A nevet és az emailt is add meg!")
    else:
        try:
            saved = create_ugyfel(API_URL, {
                "name": name.strip(), "email": email.strip(), "szul": szul
            })
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            st.session_state["created_count"] += 1
            st.session_state["notice"] = f"Mentve, azonosító: {saved['id']}"
            load_ugyfelek.clear()  # Csak ennek a függvénynek az összes szűrését üríti.
            st.rerun()  # Megállítja ezt a futást, és a szkriptet elölről indítja.

st.write("Mentések ebben a munkamenetben:", st.session_state["created_count"])
min_szul = st.selectbox("Legkorábbi születési év", [1900, 2000, 2010, 2020], key="szul")
limit = st.selectbox("Betöltési korlát", [10, 25, 50, 100], index=3, key="limit")
keresett_keresztnev = st.text_input("Keresett keresztnév", key="keresztnev")
if st.button("Lista frissítése", key="refresh"):
    st.cache_data.clear()  # Az alkalmazás összes adatcache-ét üríti, más munkamenetekét is.

try:
    with st.spinner("Adatok betöltése..."):
        ugyfelek = load_ugyfelek(API_URL, keresett_keresztnev, min_szul, limit)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()  # Ne próbáljunk hiányzó adatokból táblázatot készíteni.

st.metric("Betöltött ügyfelek", len(ugyfelek))
if not ugyfelek:
    st.info("Nincs találat a szűrésre.")
else:
    # A lista elemei sorok, a szótárkulcsok oszlopnevek lesznek.
    frame = pd.DataFrame(ugyfelek)
    st.dataframe(frame, hide_index=True)
    st.metric("Ügyfelek", frame["name"].nunique())  # Eltérő értékek száma.

    # Csoportonkénti darabszám; sort_values = rendezés a darabszám szerint.
    per_name = frame.groupby("name").size().sort_values(ascending=False)
    st.write("Ügyfelek név szerint")
    st.bar_chart(per_name)

    # sort_index = rendezés az évszám szerint, nem a darabszám szerint.
    per_szulev = frame.groupby("szul").size().sort_index()
    # A reindex a kimaradó éveket is felveszi; a hiányzó darabszám 0 lesz.
    all_years = range(int(per_szulev.index.min()), int(per_szulev.index.max()) + 1)
    per_szulev = per_szulev.reindex(all_years, fill_value=0)
    st.write("Ügyfelek születési évenként")
    st.line_chart(per_szulev)
    # Ezek a szűrt, betöltött rekordok mutatói, nem feltétlenül a teljes adatbázisé.

# Az expander összecsukható felületrész. A fájlt az automatizalas.py állítja elő.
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

# A ttl nem indít újrafutást: lejárat után a következő hívás tölti újra az adatot.
# A külön ütemező sem indít böngészőfrissítést; a mentés a következő újrafutáskor látszik.