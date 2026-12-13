import time

import requests
import streamlit as st

from frontend_common import (
    API_URL,
    error_message,
    load_duplicate_emails,
    load_ugyfelek,
    require_login,
    update_ugyfel,
)

st.title("Ügyfél szerkesztése")

if not require_login():
    st.stop()

try:
    ugyfelek = load_ugyfelek(API_URL, "", 1930, 100)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()

if not ugyfelek:
    st.info("Nincs szerkeszthető ügyfél.")
    st.stop()

def customer_label(customer: dict) -> str:
    return (
        f"{customer['id']} – {customer['vezeteknev']} {customer['keresztnev']} "
        f"({customer['email']})"
    )

customer = st.selectbox(
    "Szerkesztendő ügyfél",
    ugyfelek,
    format_func=customer_label,
    key="edit_customer",
)

with st.form(f"edit_customer_{customer['id']}"):
    vezeteknev = st.text_input(
        "Vezetéknév",
        value=customer["vezeteknev"],
        key=f"edit_surname_{customer['id']}",
    )
    keresztnev = st.text_input(
        "Keresztnév",
        value=customer["keresztnev"],
        key=f"edit_firstname_{customer['id']}",
    )
    email = st.text_input(
        "Email",
        value=customer["email"],
        key=f"edit_email_{customer['id']}",
    )
    szul = st.number_input(
        "Születési év",
        min_value=1930,
        max_value=time.localtime().tm_year - 18,
        value=customer["szul"],
        step=1,
        key=f"edit_birth_year_{customer['id']}",
    )
    submitted = st.form_submit_button("Módosítás mentése")

if submitted:
    if not vezeteknev.strip() or not keresztnev.strip() or not email.strip():
        st.warning("A vezetéknév, keresztnév és az emailt is add meg!")
    else:
        try:
            update_ugyfel(
                API_URL,
                customer,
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
            load_ugyfelek.clear()
            load_duplicate_emails.clear()
            st.success("Az ügyfél adatai sikeresen módosultak.")
