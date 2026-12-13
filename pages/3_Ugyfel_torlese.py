import requests
import streamlit as st

from frontend_common import (
    API_URL,
    delete_ugyfel,
    error_message,
    load_duplicate_emails,
    load_ugyfelek,
    require_login,
)

st.title("Ügyfél törlése")

if not require_login():
    st.stop()

try:
    ugyfelek = load_ugyfelek(API_URL, "", 1930, 100)
except (requests.RequestException, ValueError) as error:
    st.error(error_message(error))
    st.stop()

if not ugyfelek:
    st.info("Nincs törölhető ügyfél.")
    st.stop()

def customer_label(customer: dict) -> str:
    return (
        f"{customer['id']} – {customer['vezeteknev']} {customer['keresztnev']} "
        f"({customer['email']})"
    )

customer = st.selectbox(
    "Törlendő ügyfél",
    ugyfelek,
    format_func=customer_label,
    key="delete_customer",
)

with st.form("delete_customer_form"):
    confirmed = st.checkbox("Megerősítem az ügyfél törlését.")
    submitted = st.form_submit_button("Ügyfél törlése")

if submitted:
    if not confirmed:
        st.warning("A törléshez előbb erősítsd meg a műveletet.")
    else:
        try:
            delete_ugyfel(API_URL, customer)
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            load_ugyfelek.clear()
            load_duplicate_emails.clear()
            st.success(
                f"Törölve: {customer['vezeteknev']} {customer['keresztnev']} "
                f"(azonosító: {customer['id']})."
            )
