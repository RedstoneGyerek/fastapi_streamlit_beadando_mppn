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
def load_books(base_url: str, min_year: int, limit: int) -> list[dict]:
    # A kulcsot a függvény kódja és argumentumai adják: a szűrések nem keverednek.
    # A cache_data minden hívónak saját adatmásolatot ad; itt közös, nyilvános lista van.
    # Felhasználófüggő adatot nem szabad azonos cache-kulcs alatt másoknak visszaadni.
    response = requests.get(
        f"{base_url}/books", params={"min_year": min_year, "limit": limit},
        timeout=(3, 5),  # Kapcsolódási és olvasási időkorlát, nem teljes futásidő.
    )
    # A sikeres JSON-feldolgozás nem bizonyítja a HTTP-kérés sikerét.
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not {"id", "title", "author", "year"} <= row.keys()
        for row in rows
    ):
        raise ValueError("A backend nem a várt könyvlistát küldte.")
    return rows

def create_book(base_url: str, payload: dict) -> dict:
    # A json= elkészíti a JSON-kéréstörzset és a megfelelő Content-Type fejlécet.
    # Író műveletet nem cache-elünk. A validálás végső helye továbbra is a backend.
    response = requests.post(f"{base_url}/books", json=payload, timeout=(3, 5))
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

st.title("Könyvek")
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

st.subheader("Új könyv")
# A form együtt küldi el a mezőket, nem futtat újra minden mezőváltozásra.
with st.form("new_book"):
    title = st.text_input("Cím", key="title")
    author = st.text_input("Szerző", key="author")
    # A number_input egész alapértékkel int, lebegőpontos alapértékkel float értéket ad.
    year = st.number_input("Kiadás éve", min_value=1900, max_value=2100, value=2026)
    price = st.number_input("Ár (Ft)", min_value=1.0, value=3000.0, step=100.0)
    submitted = st.form_submit_button("Létrehozás")

if submitted:
    if not title.strip() or not author.strip():
        st.warning("A címet és a szerzőt is add meg.")
    else:
        try:
            saved = create_book(API_URL, {
                "title": title.strip(), "author": author.strip(), "year": year, "price": price,
            })
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            st.session_state["created_count"] += 1
            st.session_state["notice"] = f"Mentve, azonosító: {saved['id']}"
            load_books.clear()  # Csak ennek a függvénynek az összes szűrését üríti.
            st.rerun()  # Megállítja ezt a futást, és a szkriptet elölről indítja.

st.write("Mentések ebben a munkamenetben:", st.session_state["created_count"])
min_year = st.selectbox("Megjelenés legkorábban", [1900, 2000, 2010, 2020], key="min_year")
limit = st.selectbox("Betöltési korlát", [10, 25, 50, 100], index=3, key="limit")
if st.button("Lista frissítése", key="refresh"):
    st.cache_data.clear()  # Az alkalmazás összes adatcache-ét üríti, más munkamenetekét is.

try:
    with st.spinner("Adatok betöltése..."):
        books = load_books(API_URL, min_year, limit)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()  # Ne próbáljunk hiányzó adatokból táblázatot készíteni.

st.metric("Betöltött könyvek", len(books))
if not books:
    st.info("Nincs találat a szűrésre.")
else:
    # A lista elemei sorok, a szótárkulcsok oszlopnevek lesznek.
    frame = pd.DataFrame(books)
    st.dataframe(frame, hide_index=True)
    st.metric("Szerzők", frame["author"].nunique())  # Eltérő értékek száma.
    if "price" in frame.columns:
        st.metric("Átlagár (Ft)", f"{frame['price'].mean():.0f}")

    # Csoportonkénti darabszám; sort_values = rendezés a darabszám szerint.
    per_author = frame.groupby("author").size().sort_values(ascending=False)
    st.write("Könyvek szerzőnként")
    st.bar_chart(per_author)

    # sort_index = rendezés az évszám szerint, nem a darabszám szerint.
    per_year = frame.groupby("year").size().sort_index()
    # A reindex a kimaradó éveket is felveszi; a hiányzó darabszám 0 lesz.
    all_years = range(int(per_year.index.min()), int(per_year.index.max()) + 1)
    per_year = per_year.reindex(all_years, fill_value=0)
    st.write("Könyvek kiadási évenként")
    st.line_chart(per_year)
    # Ezek a szűrt, betöltött rekordok mutatói, nem feltétlenül a teljes adatbázisé.

# Az expander összecsukható felületrész. A fájlt az automatizalas.py állítja elő.
with st.expander("Az automatizálás legutóbbi mentése"):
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