import time

import requests
import streamlit as st

from frontend_common import (
    API_URL,
    create_ugyfel,
    error_message,
    load_duplicate_emails,
    load_ugyfelek,
    require_login,
)

st.title("Új ügyfél")

if not require_login():
    st.stop()

with st.form("new_ugyfel"):
    vezeteknev = st.text_input("Vezetéknév")
    keresztnev = st.text_input("Keresztnév")
    email = st.text_input("Email")
    szul = st.number_input(
        "Születési év",
        min_value=1930,
        max_value=time.localtime().tm_year - 18,
        step=1,
    )
    submitted = st.form_submit_button("Létrehozás")

if submitted:
    if not vezeteknev.strip() or not keresztnev.strip() or not email.strip():
        st.warning("A vezetéknév, keresztnév és az emailt is add meg!")
    else:
        try:
            saved = create_ugyfel(
                API_URL,
                {
                    "vezeteknev": vezeteknev.strip(),
                    "keresztnev": keresztnev.strip(),
                    "email": email.strip(),
                    "szul": szul,
                },
            )
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            st.session_state["created_count"] = (
                st.session_state.get("created_count", 0) + 1
            )
            load_ugyfelek.clear()
            load_duplicate_emails.clear()
            st.success(f"Az ügyfél létrehozva. Azonosító: {saved['id']}")

st.write(
    "Létrehozások ebben a munkamenetben:",
    st.session_state.get("created_count", 0),
)
