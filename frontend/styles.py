"""Colours, fonts and layout rules (CSS)."""
import streamlit as st

CSS = '''<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@600;700;800&display=swap');
:root{--ink:#292c3d;--muted:#707486;--teal:#00645f;--orange:#ff633d;--line:#e9edf3;--canvas:#fcfbf7}
html,body,[class*="css"]{font-family:'DM Sans',sans-serif;color:var(--ink)}.stApp{background:var(--canvas)}
.block-container{max-width:1600px;padding:1rem 2rem 3rem}
[data-testid="stSidebar"]{background:#292c3d;min-width:250px!important}[data-testid="stSidebar"]>div:first-child{background:#292c3d}
[data-testid="stSidebar"] *{color:#f6f7fb}[data-testid="stSidebar"] button{border:0!important;background:transparent!important;text-align:left!important;border-radius:8px!important;font-size:1rem!important;font-weight:600!important;padding:.4rem .65rem!important}[data-testid="stSidebar"] button:hover{background:rgba(255,255,255,.1)!important}
.brand{font:800 1.25rem Manrope,sans-serif;letter-spacing:-.04em;padding:.3rem 0 .9rem;color:white}.brand b{color:#ff633d}.brand .mark{color:#ff633d;font-size:1.35rem}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] hr{border-color:#555969}
header[data-testid="stHeader"]{background:transparent}div[data-testid="stToolbar"]{display:none!important}
.page-title{font:800 1.8rem Manrope,sans-serif;letter-spacing:-.04em;color:var(--ink);margin:.5rem 0 1rem}
.muted{font-size:.85rem;color:var(--muted);line-height:1.5}.metric{font:800 2rem Manrope,sans-serif;letter-spacing:-.05em;color:var(--ink)}.unit{font:600 .85rem 'DM Sans',sans-serif;color:var(--muted)}
.coach{background:linear-gradient(120deg,#f4d9e8,#b9d8d4);border-radius:13px;padding:1.25rem;margin-bottom:1rem}.coach h3{font:800 1.08rem Manrope;color:var(--ink);margin:0 0 .7rem}.coach p{background:rgba(255,255,255,.65);padding:.8rem 1rem;border-radius:10px;line-height:1.5;margin:0;color:var(--ink)}
.topbar{border-bottom:1px solid #e7e8ed;margin:-.8rem -2rem 1rem;padding:.35rem 2rem .55rem;background:#fafbff}
div[data-testid="stButton"]>button{border-radius:9px;font-weight:700;border-color:#e7eaf0;color:var(--ink);background:#fff}div[data-testid="stButton"]>button[kind="primary"]{background:#00645f;border-color:#00645f;color:#fff}
div[data-baseweb="select"]>div,div[data-baseweb="input"]>div{background:#fff!important;color:var(--ink)!important}
@media(max-width:850px){.block-container{padding:.75rem 1rem 2rem}.topbar{margin:-.6rem -1rem .8rem;padding:.35rem 1rem .55rem}.stHorizontalBlock{flex-wrap:wrap!important;gap:.6rem!important}.stHorizontalBlock>[data-testid="stColumn"]{flex:1 1 46%!important;min-width:46%!important}}
</style>'''


def apply():
    st.markdown(CSS, unsafe_allow_html=True)
