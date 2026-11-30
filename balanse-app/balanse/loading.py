"""The loading screen: the balance scale drawing itself while the app starts and the data loads.

Kept free of heavy imports, so app.py can show it before the rest of the app is imported.
Streamlit shows its own grey placeholder boxes before any app code runs; this screen
takes over as soon as the script starts.
"""
from __future__ import annotations

import time

import streamlit as st

CYCLE_SECONDS = 2.4          # one full draw and retract; the same 2.4s as the animations below
FIRST_DRAW_SECONDS = 0.15    # on first open the browser draws the screen this much after it is sent
UNTIL = "_loader_until"      # the earliest moment the screen now showing may be removed

# Drawn with st.markdown, because st.html removes inline SVG. So: no asterisks and no blank lines in
# the fragment (markdown would break it). The first style rules make the screen fill the window; they only
# apply while the loading screen is on the page, because the style leaves with it. They are more
# specific than the sign-in screen's rules, which are still on the page right after signing in.
SCREEN = """
<div class="bal-load-screen" role="status" aria-label="Loading your business">
  <svg class="bal-load-logo" viewBox="0 0 64 56" aria-hidden="true">
    <path class="bal-load-part bal-load-beam" pathLength="1" d="M32 14 H58 M32 14 H6"/>
    <path class="bal-load-part bal-load-post" pathLength="1" d="M32 14 V50"/>
    <path class="bal-load-part bal-load-strings" pathLength="1" d="M6 14 L2 33 M6 14 L22 33 M58 14 L42 33 M58 14 L62 33"/>
    <path class="bal-load-part bal-load-pans" pathLength="1" d="M2 33 Q12 45 22 33 M42 33 Q52 45 62 33"/>
    <path class="bal-load-part bal-load-base" pathLength="1" d="M18 51 H46"/>
  </svg>
  <div class="bal-load-text bal-load-name">BALANSE</div>
  <div class="bal-load-text bal-load-note">Loading your business</div>
</div>
<style>
html .stApp { background:#0F1B2D !important; }
[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stMain"] [data-stale="true"] { display:none !important; }
[data-testid="stMain"] { overflow:hidden !important; }
.stApp [data-testid="stMain"] [data-testid="stMainBlockContainer"] { max-width:none !important; padding:0 !important; }
.bal-load-screen { width:100%; min-height:100vh; box-sizing:border-box; background:#0F1B2D;
  display:flex; flex-direction:column; align-items:center; justify-content:center; gap:16px;
  font-family:'Outfit',system-ui,sans-serif; line-height:1.3; }
.bal-load-logo { width:96px; height:84px; fill:none; stroke:#FFFFFF; stroke-width:2;
  stroke-linecap:butt; stroke-linejoin:miter; }
.bal-load-part { stroke-dasharray:1; stroke-dashoffset:1; animation:2.4s ease-in-out infinite; }
.bal-load-beam { animation-name:bal-load-beam; }
.bal-load-post { animation-name:bal-load-post; }
.bal-load-strings { animation-name:bal-load-strings; }
.bal-load-pans { animation-name:bal-load-pans; }
.bal-load-base { animation-name:bal-load-base; }
.bal-load-text { animation:bal-load-fade 2.4s ease-in-out infinite; }
.bal-load-name { font-size:20px; font-weight:700; letter-spacing:.04em; color:#FFFFFF; }
.bal-load-note { font-size:13px; font-weight:400; color:#9FB0C6; }
@keyframes bal-load-beam {
  0% { stroke-dashoffset:1; } 7.5%, 89.17% { stroke-dashoffset:.49; } 95.83%, 100% { stroke-dashoffset:1; } }
@keyframes bal-load-post {
  0%, 7.5% { stroke-dashoffset:1; } 15%, 82.5% { stroke-dashoffset:0; } 89.17%, 100% { stroke-dashoffset:1; } }
@keyframes bal-load-strings {
  0%, 15% { stroke-dashoffset:1; } 22.5%, 75.83% { stroke-dashoffset:.71; } 82.5%, 100% { stroke-dashoffset:1; } }
@keyframes bal-load-pans {
  0%, 22.5% { stroke-dashoffset:1; } 30%, 69.17% { stroke-dashoffset:.49; } 75.83%, 100% { stroke-dashoffset:1; } }
@keyframes bal-load-base {
  0%, 30% { stroke-dashoffset:1; } 37.5%, 62.5% { stroke-dashoffset:0; } 69.17%, 100% { stroke-dashoffset:1; } }
@keyframes bal-load-fade { 0% { opacity:0; } 37.5%, 62.5% { opacity:1; } 95.83%, 100% { opacity:0; } }
@media (prefers-reduced-motion: reduce) {
  .bal-load-part { animation:none; stroke-dashoffset:0; }
  .bal-load-text { animation:none; opacity:1; }
}
</style>
"""


def show(placeholder, *, first_open: bool = False) -> None:
    """Draw the loading screen in an st.empty() placeholder. hide() removes it."""
    wait = CYCLE_SECONDS + (FIRST_DRAW_SECONDS if first_open else 0)
    st.session_state.setdefault(UNTIL, time.monotonic() + wait)   # drawing it again does not restart the clock
    placeholder.markdown(SCREEN, unsafe_allow_html=True)


def hide(placeholder, *, hold: bool = True) -> None:
    """Remove the loading screen, first letting one full animation play (hold=False removes it at once).

    Waits only when the screen is showing, so ordinary clicks are never slowed down.
    """
    until = st.session_state.get(UNTIL)
    if until is not None and hold:
        time.sleep(max(0.0, until - time.monotonic()))
    st.session_state.pop(UNTIL, None)     # after the wait: an interrupted run finishes it next time
    placeholder.empty()
