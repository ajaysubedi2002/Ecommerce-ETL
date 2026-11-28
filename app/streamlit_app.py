"""E-commerce analytics dashboard (reads the analytics/mart schemas as the read-only analyst role)."""

import streamlit as st

st.set_page_config(page_title="E-commerce Analytics", page_icon="📊", layout="wide")

pages = st.navigation(
    {
        "Analytics": [
            st.Page("views/overview.py", title="Overview", icon=":material/insights:", default=True),
            st.Page("views/customers.py", title="Customers", icon=":material/group:"),
            st.Page("views/products.py", title="Products & Returns", icon=":material/inventory_2:"),
        ],
        "Operations": [
            st.Page("views/data_quality.py", title="Pipeline & Data Quality", icon=":material/verified:"),
        ],
    }
)
st.sidebar.caption("Data: UCI Online Retail (UK gift retailer, Dec 2010 – Dec 2011). Customer IDs are hashed.")
pages.run()
