"""Reusable Streamlit placeholders for data reads."""
from contextlib import contextmanager
from html import escape

import streamlit as st


@contextmanager
def loading_skeleton(label="Memuat data", *, cards=4, panels=(2, 1)):
    """Show KPI placeholders, a full-width chart and optional weighted panels."""
    items = "".join('<div class="nhg-sk-card"></div>' for _ in range(cards))
    blocks = "".join(f'<div class="nhg-sk-panel" style="flex:{int(weight)}"></div>' for weight in panels)
    slot = st.empty()
    try:
        slot.html(
            f'<div class="nhg-sk" role="status" aria-label="{escape(label)}" aria-busy="true">'
            f'<div class="nhg-sk-title"></div><div class="nhg-sk-row">{items}</div>'
            f'<div class="nhg-sk-panel"></div><div class="nhg-sk-row">{blocks}</div></div>'
        )
        yield
    finally:
        slot.empty()
