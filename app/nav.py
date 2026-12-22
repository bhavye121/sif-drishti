"""The sidebar links, written out by hand so we control what each one is called.

Streamlit's automatic sidebar names every entry after its FILE name, which would show the first
page as "streamlit app". We turn that automatic list off in .streamlit/config.toml
([client] showSidebarNavigation = false) and draw these three links instead.

That is a supported setting, not a trick: we deliberately did not hide the automatic sidebar with
injected CSS, because CSS that targets Streamlit's internal class names breaks silently when
Streamlit updates.

No file was renamed to do this, and the start command is still:
    streamlit run app/streamlit_app.py
"""
import streamlit as st

from app import ui

# Paths are relative to the main script (app/streamlit_app.py), which is what st.page_link expects.
# The icons are Streamlit's own built-in Material icons, so no picture files are needed.
PAGES = [
    ("streamlit_app.py", "Analyse a report", ":material/edit_note:"),
    ("pages/2_HSE_dashboard.py", "HSE dashboard", ":material/dashboard:"),
    ("pages/3_Review_queue.py", "Review queue", ":material/fact_check:"),
]
REVIEW_QUEUE_PAGE = PAGES[2][0]


def sidebar_links():
    """Draw the three page links. Every page calls this once, at the top.

    It also adds our style sheet (app/ui.py) to the page, so every page gets the same look.
    """
    ui.inject_css()
    with st.sidebar:
        ui.brand()
        try:
            for path, label, icon in PAGES:
                st.page_link(path, label=label, icon=icon)
        except Exception:                       # noqa: BLE001
            # Streamlit works out these paths from the script you STARTED. If somebody starts a
            # page file directly (streamlit run app/pages/2_HSE_dashboard.py), the other pages
            # cannot be found. Say how to start it properly instead of crashing the page.
            st.warning("Start the app with:\n\n`streamlit run app/streamlit_app.py`\n\n"
                       "then use these links.")
        st.divider()
        st.caption("Synthetic data, not real OIL incidents. "
                   "A human HSE officer is always the final authority.")
