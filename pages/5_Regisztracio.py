import requests
import streamlit as st

from frontend_common import API_URL, error_message, register_user

st.title("Regisztráció")

with st.form("registration_form"):
    username = st.text_input("Felhasználónév")
    password = st.text_input("Jelszó", type="password")
    password_confirmation = st.text_input("Jelszó megerősítése", type="password")
    submitted = st.form_submit_button("Regisztráció")

if submitted:
    if not username.strip() or not password:
        st.warning("Add meg a felhasználónevet és a jelszót.")
    elif password != password_confirmation:
        st.warning("A két jelszó nem egyezik.")
    else:
        try:
            user = register_user(API_URL, username.strip(), password)
        except (requests.RequestException, ValueError) as error:
            st.error(error_message(error))
        else:
            st.success(f"A regisztráció sikeres: {user['username']}.")
            st.info("Most jelentkezz be a Bejelentkezés oldalon.")
