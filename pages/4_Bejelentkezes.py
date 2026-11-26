import requests
import streamlit as st

from frontend_common import (
    API_URL,
    error_message,
    get_api_session,
    login_user,
    logout_user,
)

st.title("Bejelentkezés")

username = st.session_state.get("authenticated_username")
if username:
    st.success(f"Bejelentkezve: {username}")
    if st.button("Kijelentkezés"):
        try:
            logout_user(
                API_URL, st.session_state["authenticated_session"]
            )
        except requests.RequestException as error:
            st.error(error_message(error))
        else:
            get_api_session().cookies.clear()
            st.session_state.pop("authenticated_username", None)
            st.session_state.pop("authenticated_session", None)
            st.success("Sikeresen kijelentkeztél.")
            st.rerun()
else:
    with st.form("login_form"):
        login_username = st.text_input("Felhasználónév")
        password = st.text_input("Jelszó", type="password")
        submitted = st.form_submit_button("Bejelentkezés")

    if submitted:
        if not login_username.strip() or not password:
            st.warning("Add meg a felhasználónevet és a jelszót.")
        else:
            try:
                user = login_user(API_URL, login_username.strip(), password)
            except (requests.RequestException, ValueError) as error:
                st.error(error_message(error))
            else:
                st.session_state["authenticated_username"] = user["username"]
                st.session_state["authenticated_session"] = user
                st.rerun()
