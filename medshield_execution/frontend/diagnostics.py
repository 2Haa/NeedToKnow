"""Keep rendering exceptions in the local process log, never in the UI."""
import logging

import streamlit as st

log = logging.getLogger("medshield.frontend")


def render_failure(message):
    # The trusted demo launcher redirects this process stream to launch-logs
    # outside the repo. Never pass exception strings to a Streamlit widget.
    log.exception("MedShield frontend operation failed")
    st.error(message)
