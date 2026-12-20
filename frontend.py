from pathlib import Path
import httpx
import pandas as pd
import requests
import streamlit as st
import time

from automatizalas import load_snapshot
from frontend_common import (
    API_URL,
    error_message,
    load_duplicate_emails,
    load_ugyfelek,
)

print("frontend.py átvette az API_URL-t:", API_URL)

SNAPSHOT = Path(__file__).with_name("snapshot.json")

@st.cache_resource
def get_client(base_url: str) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=5.0)

st.title("Ügyfelek AB")

st.session_state.setdefault("created_count", 0)

if st.button("Kapcsolat ellenőrzése", key="health"):
    try:
        response = get_client(API_URL).get("/health")
        response.raise_for_status()
        st.write(response.json())
    except (httpx.HTTPError, ValueError) as error:
        st.error(f"A kapcsolatellenőrzés nem sikerült: {error}")

min_szul = st.number_input("Legkorábbi születési év", key="min_szul", step=1, min_value=1930, max_value=time.localtime().tm_year-18)
limit = st.selectbox("Betöltési korlát", [10, 25, 50, 100], index=3, key="limit")
keresett_keresztnev = st.text_input("Keresett keresztnév", key="ker_keresztnev")
if st.button("Lista frissítése", key="refresh"):
    st.cache_data.clear()

try:
    with st.spinner("Adatok betöltése..."):
        ugyfelek = load_ugyfelek(API_URL, keresett_keresztnev, min_szul, limit)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()

st.metric("Betöltött ügyfelek", len(ugyfelek))
if not ugyfelek:
    st.info("Nincs találat a szűrésre.")
else:
    frame = pd.DataFrame(
        [
            {key: value for key, value in customer.items() if key != "_links"}
            for customer in ugyfelek
        ]
    )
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

st.subheader("Lehetséges duplikált ügyfelek")
st.caption(
    "A szabály a szóközök eltávolítása és a kis-/nagybetűk egységesítése után "
    "azonos email-címeket csoportosít."
)
try:
    duplicate_groups = load_duplicate_emails(API_URL)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
else:
    if duplicate_groups:
        st.dataframe(pd.DataFrame(duplicate_groups), hide_index=True)
    else:
        st.info("Nem találtunk azonos email-című ügyfeleket.")

with st.expander("Legutóbbi mentés"):
    if SNAPSHOT.exists():
        try:
            snapshot = load_snapshot(SNAPSHOT)
            st.write("Mentés ideje (UTC):", snapshot["updated_at"])
            st.dataframe(snapshot["recent"], hide_index=True)
        except (OSError, ValueError, KeyError, TypeError) as error:
            st.warning(f"A mentés nem olvasható: {error}")
    else:
        st.info("Előbb futtasd az automatizalas.py fájlt.")