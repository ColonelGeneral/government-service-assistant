"""Plain-language front end for the government scheme assistant."""
import csv
import html
import json
from datetime import datetime
from pathlib import Path

import extra_streamlit_components as stx
import streamlit as st

from src.auth import (
    authenticate_account,
    authenticate_session,
    create_account,
    create_login_session,
    initialize_auth_db,
    revoke_login_session,
)
from src.ensemble import retrieve_ensemble


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
AUTH_DATABASE = DATA / "users.sqlite3"

st.set_page_config(
    page_title="Scheme Guide",
    page_icon="🇮🇳",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.session_state.setdefault("page", "home")
st.session_state.setdefault("dark_theme", False)
cookie_manager = stx.CookieManager(key="scheme_guide_auth_cookie_manager")
browser_cookies = st.context.cookies
LOGIN_COOKIE = "scheme_guide_session"


def _cookie_is_secure():
    """Use Secure cookies on hosted HTTPS sites while supporting localhost."""
    try:
        host = st.context.headers.get("Host", "").split(":", 1)[0].lower()
    except Exception:
        host = ""
    return host not in {"localhost", "127.0.0.1", "0.0.0.0", ""}


def _establish_login(username):
    token, expiry = create_login_session(AUTH_DATABASE, username)
    if not token or not expiry:
        st.session_state["auth_notice"] = "The login session could not be saved. Please try signing in again."
        return False
    st.session_state["auth_user"] = username
    st.session_state["auth_session_token"] = token
    st.session_state["auth_cookie_to_set"] = (token, expiry)
    return True


def _delete_login_cookie(key):
    try:
        cookie_manager.delete(LOGIN_COOKIE, key=key)
    except KeyError:
        # The browser cookie may exist before the component's local mirror loads.
        pass


def apply_theme():
    dark = st.session_state.get("dark_theme", False)
    if dark:
        palette = {
            "mode": "dark", "background": "#111b2b", "surface": "#1b2b40",
            "surface_alt": "#263a50", "input": "#20344a", "text": "#f1f5f9", "muted": "#bbc9d8",
            "border": "#405770", "primary": "#57c8b0", "primary_text": "#102b2b",
            "accent": "#f0b75e", "alert": "#482f39", "hero_a": "#183d47", "hero_b": "#34304e",
        }
    else:
        palette = {
            "mode": "light", "background": "#dce9e9", "surface": "#f2f6ef",
            "surface_alt": "#c9dfdc", "input": "#fbf3e5", "text": "#18363a", "muted": "#506c70",
            "border": "#a9c9c6", "primary": "#087f74", "primary_text": "#ffffff",
            "accent": "#b56543", "alert": "#f6ded5", "hero_a": "#b8ded8", "hero_b": "#f0d5b4",
        }
    st.markdown(
        f"""<style>
        :root {{ color-scheme: {palette['mode']}; }}
        html, body, .stApp, [data-testid="stAppViewContainer"] {{
            background: {palette['background']} !important;
            color: {palette['text']} !important;
        }}
        [data-testid="stHeader"] {{ background: transparent; }}
        [data-testid="stMainBlockContainer"] {{ max-width: 1740px; width: 100%; padding: 1.1rem clamp(1rem, 3vw, 3rem) 5rem; }}
        [data-testid="stSidebar"] {{ display: none; }}
        h1, h2, h3, h4, p, label, [data-testid="stMarkdownContainer"] {{ color: {palette['text']} !important; }}
        [data-testid="stCaptionContainer"], small {{ color: {palette['muted']} !important; }}
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background: {palette['surface']} !important;
            border-color: {palette['border']} !important;
            border-radius: 18px !important;
        }}
        [data-testid="stTextInput"] div[data-baseweb="input"],
        [data-testid="stTextInput"] div[data-baseweb="base-input"],
        [data-testid="stTextInput"] input,
        [data-testid="stTextArea"] textarea {{
            color: {palette['text']} !important;
            background: {palette['input']} !important;
            border: 1px solid {palette['border']} !important;
            border-radius: 12px !important;
            caret-color: {palette['primary']} !important;
        }}
        [data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {{ min-height: 2.8rem; }}
        [data-testid="stTextInput"] input:focus, [data-testid="stTextArea"] textarea:focus {{ border-color: {palette['primary']} !important; box-shadow: 0 0 0 1px {palette['primary']} !important; }}
        [data-testid="stTextInput"] input::placeholder, [data-testid="stTextArea"] textarea::placeholder {{ color: {palette['muted']} !important; opacity: 1; }}
        [data-testid="stSelectbox"] [data-baseweb="select"] > div {{ background: {palette['surface']} !important; border-color: {palette['border']} !important; color: {palette['text']} !important; }}
        [data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {{ background: {palette['surface']} !important; }}
        [role="option"] {{ background: {palette['surface']} !important; color: {palette['text']} !important; }}
        [data-testid="stAlert"] {{ background: {palette['alert']} !important; border: 1px solid {palette['border']} !important; border-radius: 12px !important; }}
        [data-testid="stAlert"] *, [data-testid="stAlert"] p, [data-testid="stAlert"] div {{ color: {palette['text']} !important; }}
        [role="alert"] {{ background: {palette['alert']} !important; color: {palette['text']} !important; }}
        [role="alert"] * {{ color: {palette['text']} !important; }}
        [data-testid="stToggle"] label, [data-testid="stToggle"] p {{ color: {palette['text']} !important; }}
        [data-testid="stToggle"] [role="switch"] {{ background: {palette['border']} !important; border-color: {palette['border']} !important; }}
        [data-testid="stToggle"] [role="switch"][aria-checked="true"] {{ background: {palette['primary']} !important; border-color: {palette['primary']} !important; }}
        [data-testid="stFormSubmitButton"] button[kind="primary"],
        [data-testid="stButton"] button[kind="primary"] {{
            color: {palette['primary_text']} !important;
            background: {palette['primary']} !important;
            border: 0 !important;
            border-radius: 12px !important;
            min-height: 2.75rem;
            font-weight: 650;
        }}
        [data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button {{
            border-radius: 11px !important; border-color: {palette['border']} !important;
        }}
        [data-testid="stButton"] button:not([kind="primary"]),
        [data-testid="stFormSubmitButton"] button:not([kind="primary"]) {{
            color: {palette['text']} !important;
            background: {palette['surface']} !important;
        }}
        [data-testid="stButton"] button:not([kind="primary"]):hover,
        [data-testid="stFormSubmitButton"] button:not([kind="primary"]):hover {{ border-color: {palette['primary']} !important; }}
        [data-testid="stTabs"] button {{ color: {palette['muted']} !important; }}
        .brand, .brand * {{
            color: {palette['text']}; font-size: 1.25rem; font-weight: 750; letter-spacing: -.03em;
            pointer-events: none !important; user-select: none !important; -webkit-user-select: none !important;
        }}
        .brand-mark {{ color: {palette['primary']}; }}
        .hero-kicker {{ color: {palette['primary']}; font-size: .76rem; font-weight: 750; letter-spacing: .13em; text-transform: uppercase; margin-bottom: .8rem; }}
        .hero-title {{ color: {palette['text']}; font-size: clamp(2.2rem, 5vw, 3.5rem); line-height: 1.08; letter-spacing: -.055em; font-weight: 760; margin: 0 0 1rem; }}
        .hero-copy {{ color: {palette['muted']}; font-size: 1.08rem; line-height: 1.65; margin-bottom: 1.5rem; }}
        .section-label {{ color: {palette['primary']}; text-transform: uppercase; letter-spacing: .1em; font-size: .72rem; font-weight: 750; }}
        .answer-title {{ color: {palette['text']}; font-size: 1.4rem; font-weight: 720; }}
        .hero-note {{ color: {palette['muted']}; font-size: .92rem; line-height: 1.55; }}
        .step-number {{ color: {palette['primary']}; font-size: .78rem; letter-spacing: .1em; font-weight: 800; }}
        .coverage-note {{ background: {palette['surface_alt']}; border: 1px solid {palette['border']}; border-radius: 16px; padding: 1rem 1.2rem; }}
        [data-testid="stButton"] button {{ min-height: 2.55rem; white-space: nowrap; }}
        [data-testid="stButton"] {{ position: relative; z-index: 2; pointer-events: auto; }}
        .hero-art {{ background: linear-gradient(135deg, {palette['hero_a']}, {palette['hero_b']}); border: 1px solid {palette['border']}; border-radius: 24px; padding: clamp(1.5rem, 3vw, 3rem); min-height: 340px; color: {palette['text']}; }}
        .hero-art-title {{ font-size: 1.65rem; line-height:1.15; font-weight:750; letter-spacing:-.035em; margin:.7rem 0 1.2rem; }}
        .art-row {{ border-top:1px solid {palette['border']}; padding:.85rem 0; display:flex; justify-content:space-between; gap:1rem; color:{palette['muted']}; }}
        .band-title {{ font-size:clamp(1.8rem,3.5vw,2.7rem); line-height:1.1; font-weight:740; letter-spacing:-.045em; }}
        .faq-answer {{ color:{palette['muted']}; line-height:1.6; }}
        a {{ color: {palette['primary']} !important; }}
        hr {{ border-color: {palette['border']}; }}
        footer {{ visibility: hidden; }}
        </style>""",
        unsafe_allow_html=True,
    )


def navigate_to(page):
    """Change the visible view without resetting the Streamlit login session."""
    st.session_state["page"] = page


def render_header(authenticated=False, page="home"):
    if not authenticated:
        columns = st.columns([7, 1.6])
        with columns[0]:
            st.markdown('<div class="brand"><span class="brand-mark">●</span> Scheme Guide</div>', unsafe_allow_html=True)
        with columns[1]:
            st.toggle("Dark mode", key="dark_theme", help="Switch between light and dark appearance.")
        apply_theme()
        return "en"

    columns = st.columns([3.4, 1.05, 1.3, 1.25, 1.65, 1.8, 1.1])

    with columns[0]:
        st.markdown('<div class="brand"><span class="brand-mark">●</span> Scheme Guide</div>', unsafe_allow_html=True)
    with columns[1]:
        st.button("Home", key="nav_home", use_container_width=True, on_click=navigate_to, args=("home",))
    with columns[2]:
        st.button("Assistant", key="nav_assistant", use_container_width=True, on_click=navigate_to, args=("assistant",))
    with columns[3]:
        st.button("About", key="nav_about", use_container_width=True, on_click=navigate_to, args=("home",))
    with columns[4]:
        st.selectbox("Language", ["English", "हिन्दी"], key="answer_language", label_visibility="collapsed")
    with columns[5]:
        st.toggle("Dark mode", key="dark_theme", help="Switch between light and dark appearance.")
    with columns[6]:
        if st.button("Log out", key="logout_button"):
            token = st.session_state.get("auth_session_token") or browser_cookies.get(LOGIN_COOKIE)
            revoke_login_session(AUTH_DATABASE, token)
            _delete_login_cookie("delete_scheme_guide_session")
            for key in ("auth_user", "pending_query", "selected_scheme_id", "query_result_key", "query_result", "assistant_question"):
                st.session_state.pop(key, None)
            st.session_state.pop("auth_session_token", None)
            st.session_state["page"] = "home"
            st.rerun()
    apply_theme()
    return "hi" if st.session_state.get("answer_language") == "हिन्दी" else "en"


def _auth_notice(message):
    st.session_state["auth_notice"] = message


def render_auth():
    def submit_login():
        username = st.session_state.get("login_username", "")
        password = st.session_state.get("login_password", "")
        try:
            signed_in_user = authenticate_account(AUTH_DATABASE, username, password)
        except Exception:
            signed_in_user = None
        st.session_state.pop("login_password", None)
        if signed_in_user:
            if _establish_login(signed_in_user):
                st.session_state["page"] = "home"
                st.session_state.pop("auth_notice", None)
        else:
            _auth_notice("Username or password is incorrect.")

    def submit_signup():
        username = st.session_state.get("signup_username", "")
        password = st.session_state.get("signup_password", "")
        confirmation = st.session_state.get("signup_confirm", "")
        st.session_state.pop("signup_password", None)
        st.session_state.pop("signup_confirm", None)
        if password != confirmation:
            _auth_notice("The passwords do not match.")
            return
        try:
            created, status = create_account(AUTH_DATABASE, username, password)
        except Exception:
            created, status = False, "database_error"
        if created:
            if _establish_login(username.strip()):
                st.session_state["page"] = "home"
                st.session_state.pop("auth_notice", None)
            return
        messages = {
            "invalid_username": "Use a username 3–32 characters long containing only letters, numbers, periods, underscores, or hyphens.",
            "password_too_short": "Choose a password with at least 10 characters.",
            "password_too_long": "Passwords must be no longer than 128 characters.",
            "username_taken": "That username is already in use. Choose another one.",
            "database_error": "The account could not be created. Check the local database and try again.",
        }
        _auth_notice(messages.get(status, "The account could not be created. Please try again."))

    st.markdown('<div class="hero-kicker">YOUR SCHEME GUIDE</div>', unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.1, 1])
    with center:
        with st.container(border=True):
            st.markdown("### Welcome")
            st.caption("Sign in to find clear information about government schemes.")
            login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
            with login_tab:
                with st.form("login_form"):
                    st.text_input("Username", key="login_username")
                    st.text_input("Password", type="password", key="login_password")
                    st.form_submit_button("Log in", type="primary", use_container_width=True, on_click=submit_login)
            with signup_tab:
                with st.form("signup_form"):
                    st.text_input("Choose a username", key="signup_username", help="3–32 letters, numbers, periods, underscores, or hyphens.")
                    st.text_input("Choose a password", type="password", key="signup_password", help="Use at least 10 characters.")
                    st.text_input("Confirm password", type="password", key="signup_confirm")
                    st.form_submit_button("Create account", type="primary", use_container_width=True, on_click=submit_signup)
        notice = st.session_state.pop("auth_notice", None)
        if notice:
            st.error(notice)


def render_home():
    hero_text, hero_visual = st.columns([1.08, .92], vertical_alignment="center")
    with hero_text:
        st.markdown('<div class="hero-kicker">PUBLIC SCHEME INFORMATION · MADE CLEARER</div>', unsafe_allow_html=True)
        st.markdown('<div class="hero-title">The right information<br>for your next step.</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hero-copy">Government schemes can be difficult to compare and understand. Scheme Guide helps you explore eligibility, benefits, documents and application steps in plain language—in English or Hindi.</div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div class="hero-note">Ask in your own words. Get the relevant information available for a scheme, and a clear notice when details are missing.</div>', unsafe_allow_html=True)
        st.button(
            "Open the assistant  ↗",
            type="primary",
            key="hero_assistant",
            on_click=navigate_to,
            args=("assistant",),
        )

    with hero_visual:
        st.markdown('''<div class="hero-art">
        <div class="section-label">A CLEARER WAY FORWARD</div>
        <div class="hero-art-title">Start with what<br>you need to know.</div>
        <div class="art-row"><span>01 &nbsp; Eligibility</span><span>Who can apply?</span></div>
        <div class="art-row"><span>02 &nbsp; Benefits</span><span>What support is offered?</span></div>
        <div class="art-row"><span>03 &nbsp; Applying</span><span>What are the next steps?</span></div>
        </div>''', unsafe_allow_html=True)

    st.write("")
    st.markdown(
        '<div class="coverage-note"><strong>Designed for everyday questions.</strong> You don’t need to know how the assistant works behind the scenes. Ask about a scheme, read the available information, and follow the official link when one is provided.</div>',
        unsafe_allow_html=True,
    )
    st.write("")
    st.markdown('<div class="section-label">WHAT YOU CAN FIND HERE</div>', unsafe_allow_html=True)
    st.markdown('<div class="band-title">A scheme is more than its name.</div>', unsafe_allow_html=True)
    st.caption("Find the part that matters to you. Ask a focused question and the guide will show the relevant information available for that scheme.")
    info_points = [
        ("Eligibility", "Understand who a scheme is intended for and what conditions may apply."),
        ("Benefits", "Find the support or benefits described in the available scheme information."),
        ("Documents", "See which documents the scheme information says applicants may need."),
        ("How to apply", "Review the described application steps and where to continue."),
    ]
    info_columns = st.columns(4)
    for index, (column, (title, description)) in enumerate(zip(info_columns, info_points), start=1):
        with column:
            with st.container(border=True):
                st.markdown(f'<div class="step-number">0{index}</div>', unsafe_allow_html=True)
                st.markdown(f"**{title}**")
                st.caption(description)

    st.write("")
    st.markdown('<div id="how-it-works" class="section-label">HOW IT WORKS</div>', unsafe_allow_html=True)
    st.markdown('<div class="band-title">From a question to a useful next step.</div>', unsafe_allow_html=True)
    how_columns = st.columns(3)
    steps = [
        ("01 · Ask", "Name a scheme and ask about the detail that matters to you."),
        ("02 · Understand", "Read a concise response. If a name could refer to more than one scheme, choose the one you mean."),
        ("03 · Check", "Use the official scheme link when available to confirm current rules and application details."),
    ]
    for column, (title, description) in zip(how_columns, steps):
        with column:
            with st.container(border=True):
                st.markdown(f'<div class="step-number">{title}</div>', unsafe_allow_html=True)
                st.write(description)

    st.markdown(
        '<div class="coverage-note"><strong>Information coverage is growing.</strong> Scheme Guide is informational only; it does not determine eligibility or submit applications. Some details may not be present or recently checked, so use the official page for the latest requirements.</div>',
        unsafe_allow_html=True,
    )

    st.write("")
    st.markdown('<div class="section-label">A FEW THINGS TO KNOW</div>', unsafe_allow_html=True)
    faq_left, faq_right = st.columns(2)
    with faq_left:
        with st.expander("Does Scheme Guide submit an application for me?"):
            st.write("No. It helps you understand scheme information. Applications must be completed through the official channel listed by the scheme.")
        with st.expander("Will every scheme and detail be available?"):
            st.write("Not yet. The knowledge base is growing. If a requested detail is missing, the assistant will say so instead of inventing an answer.")
    with faq_right:
        with st.expander("Can I use it in Hindi?"):
            st.write("Yes. Choose Hindi in the header. If a reviewed Hindi source is not available, the guide will explain that and may show English source information.")
        with st.expander("Where do I confirm the latest rules?"):
            st.write("Open the official scheme page linked with an answer, when available. Requirements and dates can change.")

    st.write("")
    st.markdown('<div class="coverage-note"><div class="section-label">READY WHEN YOU ARE</div><div class="band-title">What would you like to know?</div><p class="hero-note">Add the scheme name and your question. For example, ask about eligibility, benefits, required documents or how to apply.</p></div>', unsafe_allow_html=True)
    with st.container(border=True):
        with st.form("landing_search"):
            question = st.text_input("Ask about a scheme", placeholder="e.g. Who can apply for Pradhan Mantri Awas Yojana?", key="landing_question")
            submitted = st.form_submit_button("Continue to your answer →", type="primary", use_container_width=True)
    if submitted:
        if not question.strip():
            st.warning("Enter a question to get started.")
        else:
            st.session_state["pending_query"] = question.strip()
            st.session_state["assistant_question"] = question.strip()
            st.session_state["page"] = "assistant"
            for key in ("selected_scheme_id", "query_result_key", "query_result"):
                st.session_state.pop(key, None)
            st.rerun()


def load_scheme_data():
    records_file = DATA / "processed" / "records.jsonl"
    schemes_file = DATA / "processed" / "schemes.json"
    if not records_file.exists() or not schemes_file.exists():
        return None, None, "The assistant is still being set up. Please try again once its scheme information has been prepared."
    records = [json.loads(line) for line in records_file.read_text(encoding="utf-8").splitlines() if line]
    schemes = json.loads(schemes_file.read_text(encoding="utf-8"))
    scheme_by_id = {s["scheme_id"]: s for s in schemes}
    source_csv = DATA / "myscheme" / "schemes.csv"
    if source_csv.exists():
        with source_csv.open(encoding="utf-8-sig", newline="") as source_file:
            for row in csv.DictReader(source_file):
                sid = str(row.get("slug") or "")
                if sid in scheme_by_id:
                    scheme_by_id[sid].update({
                        key: row.get(key, "")
                        for key in (
                            "short_title", "level", "state", "ministry", "department",
                            "beneficiary_type", "target_beneficiaries", "source_url",
                        )
                    })
    return records, schemes, scheme_by_id


def render_assistant(language_code):
    records, schemes, scheme_by_id = load_scheme_data()
    if records is None:
        st.warning(scheme_by_id)
        return

    st.markdown('<div class="hero-kicker">SCHEME INFORMATION</div>', unsafe_allow_html=True)
    st.markdown("## What would you like to know?")
    with st.container(border=True):
        with st.form("assistant_search"):
            question = st.text_input(
                "Your question",
                placeholder="Ask about eligibility, benefits, documents, or how to apply",
                key="assistant_question",
            )
            submitted = st.form_submit_button("Find an answer", type="primary", use_container_width=True)

    if submitted:
        if not question.strip():
            st.warning("Enter a question to continue.")
            st.session_state.pop("pending_query", None)
            st.session_state.pop("selected_scheme_id", None)
            st.session_state.pop("query_result_key", None)
            st.session_state.pop("query_result", None)
            return
        st.session_state["pending_query"] = question.strip()
        for key in ("selected_scheme_id", "query_result_key", "query_result"):
            st.session_state.pop(key, None)

    active_question = st.session_state.get("pending_query")
    if not active_question:
        return

    selected_scheme_id = st.session_state.get("selected_scheme_id")
    result_key = (active_question, language_code, selected_scheme_id)
    if st.session_state.get("query_result_key") != result_key:
        with st.spinner("Looking up scheme information…"):
            result = retrieve_ensemble(
                active_question,
                language_code,
                records,
                schemes,
                DATA / "indexes",
                selected_scheme_id=selected_scheme_id,
            )
        st.session_state["query_result_key"] = result_key
        st.session_state["query_result"] = result
    else:
        result = st.session_state["query_result"]

    status = result.get("status")
    if status == "ambiguous":
        if language_code == "hi":
            st.warning("इस नाम से मिलती-जुलती कई योजनाएँ मिलीं। कृपया सही योजना चुनें।")
        else:
            st.warning("I found several schemes with similar names. Choose the one you mean.")
        option_ids = result.get("scheme_options", [])
        for sid in option_ids:
            item = scheme_by_id.get(sid, {"scheme_name": sid})
            context = [item.get(k, "").strip() for k in ("short_title", "level", "state", "ministry", "department") if item.get(k, "").strip()]
            source_url = item.get("source_url", "").strip()
            source_link = f" · [Official scheme page]({source_url})" if source_url else ""
            scheme_title = html.escape(str(item.get("scheme_name", sid)))
            st.markdown(f"- **{scheme_title}** — {' · '.join(context) or sid}{source_link}")

        def scheme_label(sid):
            item = scheme_by_id.get(sid, {"scheme_name": sid})
            details = [item.get(k, "").strip() for k in ("short_title", "level", "state", "ministry", "department") if item.get(k, "").strip()]
            return " — ".join([item.get("scheme_name", sid), *details, f"ID: {sid}"])

        with st.form("scheme_clarification"):
            chosen_scheme = st.selectbox(
                "Which scheme do you mean?" if language_code == "en" else "आप किस योजना के बारे में पूछ रहे हैं?",
                option_ids,
                format_func=scheme_label,
            )
            continue_label = "Continue" if language_code == "en" else "आगे बढ़ें"
            clarification_submitted = st.form_submit_button(continue_label, type="primary")
        if clarification_submitted:
            st.session_state["selected_scheme_id"] = chosen_scheme
            st.session_state.pop("query_result_key", None)
            st.rerun()
        return

    if status == "ok":
        fact = result["winner"]
        with st.container(border=True):
            st.markdown('<div class="section-label">Your answer</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="answer-title">{html.escape(str(fact["scheme_name"]))}</div>', unsafe_allow_html=True)
            st.write(fact["text"])
            scheme_url = scheme_by_id.get(result.get("scheme_id"), {}).get("source_url", "").strip()
            source_url = fact.get("source_url", "").strip() or scheme_url
            if source_url:
                link_label = "Open official scheme page" if language_code == "en" else "आधिकारिक योजना पृष्ठ खोलें"
                st.markdown(f"[{link_label}]({source_url})")
            if not fact.get("checked_at"):
                note = "The source check date is not available. Confirm current rules on the official page." if language_code == "en" else "स्रोत की जाँच की तारीख उपलब्ध नहीं है। वर्तमान नियमों की पुष्टि आधिकारिक पृष्ठ पर करें।"
                st.caption(note)
        return

    if status == "verified_language_missing":
        note = (
            "इस विषय के लिए अभी सत्यापित हिंदी स्रोत उपलब्ध नहीं है। नीचे अंग्रेज़ी स्रोत की जानकारी दी गई है।"
            if language_code == "hi"
            else "There isn't a reviewed Hindi source for this topic yet. Here is the available English source information."
        )
        st.info(note)
        for fact in result.get("english_evidence", []):
            with st.container(border=True):
                st.markdown(f"**{fact['scheme_name']} · English source information**")
                st.write(fact["text"])
                source_url = fact.get("source_url", "").strip()
                if source_url:
                    st.markdown(f"[Open official scheme page]({source_url})")
        return

    if status == "source_conflict":
        message = (
            "उपलब्ध आधिकारिक जानकारी में अंतर है, इसलिए हम अनुमान से उत्तर नहीं देंगे। कृपया योजना के आधिकारिक पृष्ठ पर विवरण जाँचें।"
            if language_code == "hi"
            else "The available official information does not agree, so I can't give a reliable answer. Please check the official scheme page."
        )
    elif status == "intent_missing":
        message = (
            "बताइए कि आपको क्या जानना है—पात्रता, लाभ, आवश्यक दस्तावेज़ या आवेदन करने का तरीका।"
            if language_code == "hi"
            else "What would you like to know: eligibility, benefits, required documents, or how to apply?"
        )
    elif status == "field_missing":
        message = result.get("message", "")
    elif status in {"no_consensus", "evidence_missing"}:
        message = (
            "इस जानकारी की पर्याप्त पुष्टि नहीं हो सकी। कृपया आधिकारिक योजना पृष्ठ देखें या बाद में फिर कोशिश करें।"
            if language_code == "hi"
            else "I couldn't confirm this information well enough. Please check the official scheme page or try again later."
        )
    elif status == "indexes_missing":
        message = "सहायक अभी तैयार हो रहा है। कृपया बाद में फिर कोशिश करें।" if language_code == "hi" else "The assistant is still being set up. Please try again later."
    elif status == "stale_index":
        message = "योजना की जानकारी अपडेट हो रही है। कृपया थोड़ी देर बाद फिर कोशिश करें।" if language_code == "hi" else "Scheme information is being updated. Please try again shortly."
    elif status == "model_unavailable":
        message = "अभी खोज पूरी नहीं हो सकी। कृपया थोड़ी देर बाद फिर कोशिश करें।" if language_code == "hi" else "I couldn't complete that search just now. Please try again shortly."
    else:
        message = result.get("message", "अभी उत्तर उपलब्ध नहीं है। कृपया बाद में फिर कोशिश करें।" if language_code == "hi" else "An answer isn't available right now. Please try again later.")

    st.warning(message)
    result_scheme_id = result.get("scheme_id") or selected_scheme_id
    scheme_url = scheme_by_id.get(result_scheme_id, {}).get("source_url", "").strip()
    if scheme_url:
        link_label = "Open official scheme page" if language_code == "en" else "आधिकारिक योजना पृष्ठ खोलें"
        st.markdown(f"[{link_label}]({scheme_url})")


try:
    initialize_auth_db(AUTH_DATABASE)
except Exception:
    st.error("The local account database could not be opened. Check write access to the project's data folder.")
    st.stop()

cookie_to_set = st.session_state.pop("auth_cookie_to_set", None)
if cookie_to_set:
    token, expiry = cookie_to_set
    cookie_manager.set(
        LOGIN_COOKIE,
        token,
        key="save_scheme_guide_session",
        path="/",
        expires_at=datetime.fromisoformat(expiry),
        secure=_cookie_is_secure(),
        same_site="lax",
    )

if not st.session_state.get("auth_user"):
    saved_token = browser_cookies.get(LOGIN_COOKIE)
    restored_user = authenticate_session(AUTH_DATABASE, saved_token)
    if restored_user:
        st.session_state["auth_user"] = restored_user
        st.session_state["auth_session_token"] = saved_token
    elif saved_token:
        _delete_login_cookie("clear_invalid_scheme_guide_session")

authenticated = bool(st.session_state.get("auth_user"))
page = st.session_state.get("page", "home")
language_code = render_header(authenticated=authenticated, page=page)

if not authenticated:
    render_auth()
    st.stop()

if page == "home":
    render_home()
else:
    render_assistant(language_code)
