import os
import sys
import json
import glob
import pandas as pd
import streamlit as st
from datetime import datetime
from pathlib import Path

# Add Master_Scraper root to sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from master_scraper import MasterScraper
from core.background_sync import get_sync_manager
from core.models import flatten_tender
from config import EXPORTS_DIR, DOWNLOADS_DIR

st.set_page_config(
    page_title="India Tender Portals Hub",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Sales and operational clarity styling: large text, clear contrast
st.markdown("""
<style>
    html, body, [class*="css"] {
        font-size: 16px;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }
    h1 { font-size: 2.2rem !important; font-weight: 700 !important; }
    h2 { font-size: 1.65rem !important; font-weight: 600 !important; }
    h3 { font-size: 1.35rem !important; font-weight: 600 !important; }
    div[data-testid="stMetricLabel"] p { font-size: 1.05rem !important; font-weight: 600 !important; }
    div[data-testid="stMetricValue"] div { font-size: 1.9rem !important; font-weight: 700 !important; }
    div.stButton > button { font-size: 1.05rem !important; font-weight: 600 !important; padding: 0.6rem 1.4rem !important; }
    div[data-testid="stRadio"] label { font-size: 1.1rem !important; }
</style>
""", unsafe_allow_html=True)

# Initialize Master Scraper instance
@st.cache_resource
def get_master_scraper():
    return MasterScraper()

ms = get_master_scraper()
portals = ms.registry.get_all()
patterns = ms.registry.list_patterns()
sync_mgr = get_sync_manager()
sync_state = sync_mgr.get_status()

# Sidebar
st.sidebar.image("https://upload.wikimedia.org/wikipedia/commons/5/55/Emblem_of_India.svg", width=65)
st.sidebar.title("🏛️ Master Tenders Hub")
st.sidebar.markdown("**Unified India Tender Portals Scraper**")
st.sidebar.markdown("---")

st.sidebar.metric("Total Portals", len(portals))
st.sidebar.metric("GePNIC Coverage", f"{patterns.get('NIC_GePNIC', 0)} ({patterns.get('NIC_GePNIC', 0)/len(portals)*100:.1f}%)")
st.sidebar.metric("Architectural Patterns", len(patterns))

st.sidebar.markdown("---")
st.sidebar.markdown("### ⚙️ Quick Navigation")
nav = st.sidebar.radio(
    "Go to",
    ["🌐 Portal Directory", "⚡ Active Master Scraper", "📊 Tender Database", "📁 Documents Library"]
)
st.sidebar.markdown("---")
st.sidebar.markdown("### 🔄 Manual Portal Refresh")
if sync_state.get("running"):
    comp = int(sync_state.get("completed", 0) or 0)
    tot = max(1, int(sync_state.get("total", 53) or 53))
    st.sidebar.progress(min(1.0, comp / tot))
    st.sidebar.caption(f"[{comp}/{tot}] {sync_state.get('current_portal', '')} (+{sync_state.get('new_tenders', 0)} new)")
    sb_c1, sb_c2 = st.sidebar.columns(2)
    with sb_c1:
        if st.button("🔄 Refresh", use_container_width=True):
            st.rerun()
    with sb_c2:
        if st.button("⏹️ Stop", use_container_width=True):
            sync_mgr.stop_sync()
            st.rerun()
else:
    st.sidebar.caption(f"Last Sync: `{sync_state.get('finished_at') or 'Manual mode'}`\n\n{sync_state.get('last_message', '')}")
    if st.sidebar.button("🚀 Sync All Portals Now", use_container_width=True):
        sync_mgr.trigger_sync(force=True)
        st.rerun()

# TAB 1: Portal Directory
if nav == "🌐 Portal Directory":
    st.title("🌐 India Tender Portals Directory")
    st.markdown("Browse and filter all **53 cataloged central, state, and PSU portals** from `India_Tender_Portals.xlsx`.")

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        search_q = st.text_input("🔍 Search portal, state, organisation, or URL", "")
    with col2:
        pattern_filter = st.selectbox("Filter by Pattern", ["All Patterns"] + list(patterns.keys()))
    with col3:
        all_types = sorted(list(set([p["type"] for p in portals if p.get("type")])))
        type_filter = st.selectbox("Filter by Type", ["All Types"] + all_types)

    # Filter portals
    filtered = portals
    if search_q:
        filtered = [
            p for p in filtered
            if search_q.lower() in p["name"].lower()
            or search_q.lower() in p["url"].lower()
            or search_q.lower() in p["id"].lower()
        ]
    if pattern_filter != "All Patterns":
        filtered = [p for p in filtered if p["pattern"] == pattern_filter]
    if type_filter != "All Types":
        filtered = [p for p in filtered if p["type"] == type_filter]

    st.markdown(f"**Showing {len(filtered)} of {len(portals)} Portals**")

    # Display cards / table
    display_rows = []
    for idx, p in enumerate(filtered, 1):
        display_rows.append({
            "#": idx,
            "Portal / State Name": p["name"],
            "Pattern": p["pattern"],
            "Type": p["type"],
            "Official URL": p["url"],
            "Active Endpoint": p["active_url"],
            "Portal ID": p["id"]
        })

    df_display = pd.DataFrame(display_rows)
    st.dataframe(df_display, use_container_width=True, hide_index=True)

    # Pattern statistics breakdown
    if patterns:
        st.markdown("---")
        st.subheader("📊 Architectural Patterns Summary")
        pat_cols = st.columns(len(patterns))
        for i, (pat, cnt) in enumerate(patterns.items()):
            with pat_cols[i % len(pat_cols)]:
                st.info(f"**{pat}**\n\n### {cnt} Portals")

# TAB 2: Active Master Scraper
elif nav == "⚡ Active Master Scraper":
    st.title("⚡ Active Tender Data Scraper")
    st.markdown("Run live extraction on any portal or architectural pattern with automated AI CAPTCHA solving.")

    mode = st.radio("Scraping Mode", ["Single Portal Extraction", "Batch Pattern Extraction"], horizontal=True)

    if mode == "Single Portal Extraction":
        # Sort portals alphabetically by name
        sorted_portals = sorted(portals, key=lambda x: x["name"])
        portal_options = {f"{p['name']} ({p['pattern']} - {p['type']})": p["id"] for p in sorted_portals}
        selected_label = st.selectbox("Select Target Portal", list(portal_options.keys()))
        selected_id = portal_options[selected_label]
        target_info = ms.registry.get_by_id(selected_id)

        st.caption(f"**Portal ID:** `{target_info['id']}` | **URL:** [{target_info['url']}]({target_info['url']}) | **Pattern:** `{target_info['pattern']}`")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            limit = st.slider("Tenders Limit", 1, 100, 10)
        with c2:
            extract_all = st.checkbox("Extract All Tenders", value=False, help="Extracts all available tenders without capping at the slider limit.")
        with c3:
            extract_deep = st.checkbox("Extract Deep Specifications", value=False, help="Visits each detail page to parse nested fee, EMD, work items, and critical dates.")
        with c4:
            download_docs = st.checkbox("Download Attached Documents", value=False, help="Downloads NIT PDFs and BOQ packets directly to local storage.")

        if st.button("🚀 Start Live Scraping", type="primary"):
            log_container = st.empty()
            logs = []

            def stream_log(msg):
                logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
                log_container.code("\n".join(logs[-30:]), language="text")

            with st.spinner(f"Scraping active tenders from {target_info['name']}..."):
                try:
                    results = ms.scrape_portal(
                        selected_id,
                        limit=0 if extract_all else limit,
                        extract_deep=extract_deep,
                        download_docs=download_docs,
                        log_callback=stream_log
                    )
                    st.session_state["latest_results"] = results
                    st.success(f"Successfully extracted {len(results)} tenders from {target_info['name']}!")
                except Exception as e:
                    st.error(f"Scraping Error: {e}")

    else:
        # Batch mode
        selected_pattern = st.selectbox("Select Architectural Pattern", list(patterns.keys()))
        matching_count = patterns.get(selected_pattern, 0)
        st.caption(f"Pattern `{selected_pattern}` covers {matching_count} portals.")

        c1, c2, c3 = st.columns(3)
        with c1:
            max_limit = max(1, min(10, matching_count))
            if max_limit == 1:
                max_portals = 1
                st.metric("Portals in Batch", 1)
            else:
                max_portals = st.slider("Max Portals in Batch", 1, max_limit, min(2, max_limit))
        with c2:
            limit_per_portal = st.slider("Tenders per Portal", 1, 50, 5)
        with c3:
            batch_deep = st.checkbox("Extract Deep Specifications", value=False)

        if st.button("🚀 Launch Batch Extraction", type="primary"):
            log_container = st.empty()
            logs = []

            def stream_log(msg):
                logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
                log_container.code("\n".join(logs[-30:]), language="text")

            with st.spinner(f"Running batch extraction on {max_portals} portals..."):
                try:
                    results = ms.scrape_pattern(
                        selected_pattern,
                        max_portals=max_portals,
                        limit_per_portal=limit_per_portal,
                        extract_deep=batch_deep,
                        log_callback=stream_log
                    )
                    st.session_state["latest_results"] = results
                    st.success(f"Batch completed! Total {len(results)} tenders collected across portals.")
                except Exception as e:
                    st.error(f"Batch Error: {e}")

    # Display Extracted Results Table if present
    if "latest_results" in st.session_state and st.session_state["latest_results"]:
        results = st.session_state["latest_results"]
        st.markdown("---")
        st.subheader(f"📋 Extracted Results ({len(results)} Tenders)")

        flattened = [flatten_tender(r) for r in results]
        df_results = pd.DataFrame(flattened)
        st.dataframe(df_results, use_container_width=True)

        # Export buttons
        export_paths = ms.export_results(results, prefix="ui_scrape")
        c1, c2, c3 = st.columns(3)
        with c1:
            if "csv" in export_paths and os.path.exists(export_paths["csv"]):
                with open(export_paths["csv"], "rb") as f:
                    st.download_button("📥 Download CSV", f, file_name=os.path.basename(export_paths["csv"]), mime="text/csv")
        with c2:
            if "xlsx" in export_paths and os.path.exists(export_paths["xlsx"]):
                with open(export_paths["xlsx"], "rb") as f:
                    st.download_button("📥 Download Excel (.xlsx)", f, file_name=os.path.basename(export_paths["xlsx"]), mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        with c3:
            if "json" in export_paths and os.path.exists(export_paths["json"]):
                with open(export_paths["json"], "rb") as f:
                    st.download_button("📥 Download Full JSON", f, file_name=os.path.basename(export_paths["json"]), mime="application/json")

# TAB 3: Tender Database
elif nav == "📊 Tender Database":
    st.title("📊 Extracted Tenders Database")
    st.markdown("Browse all past exports and search across extracted tenders.")

    export_files = sorted(glob.glob(str(EXPORTS_DIR / "*.json")), reverse=True)
    auto_sync_file = str(EXPORTS_DIR / "auto_sync_latest.json")
    if auto_sync_file in export_files:
        export_files = [auto_sync_file] + [f for f in export_files if f != auto_sync_file]
    if not export_files:
        st.info("No past export files found in the exports directory yet. Run a scrape to populate data!")
    else:
        selected_file = st.selectbox("Select Export Run", export_files, format_func=lambda x: os.path.basename(x))
        try:
            with open(selected_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                data = []
        except Exception as e:
            st.error(f"Could not read `{os.path.basename(selected_file)}`: {e}")
            data = []

        if not data:
            st.info("This export file contains no tender records.")
        else:
            st.caption(f"Loaded **{len(data)} tenders** from `{os.path.basename(selected_file)}`.")
            flat_data = [flatten_tender(t) for t in data]
            df_view = pd.DataFrame(flat_data)

            # Filter
            search_filter = st.text_input("Filter tenders by title, ID, or organisation", "")
            if search_filter:
                mask = df_view.apply(lambda row: search_filter.lower() in str(row.values).lower(), axis=1)
                df_view = df_view[mask]

            st.dataframe(df_view, use_container_width=True)

            # Tender Dossier Inspector
            st.markdown("---")
            st.subheader("🔍 Deep Dossier Inspector")
            tender_ids = [t.get("Tender ID") or t.get("Ref No") or f"Tender {i}" for i, t in enumerate(data)]
            selected_tid = st.selectbox("Select Tender to Inspect Dossier", tender_ids)
            target_tender = next((t for t in data if (t.get("Tender ID") or t.get("Ref No")) == selected_tid), None)

            if target_tender:
                with st.expander("📌 Summary & Organisation", expanded=True):
                    st.write(f"**Title:** {target_tender.get('Title')}")
                    st.write(f"**Organisation:** {target_tender.get('Organisation Chain')}")
                    st.write(f"**Portal:** {target_tender.get('source_portal')} (`{target_tender.get('source_pattern')}`)")
                    st.write(f"**Tender Value:** {target_tender.get('Tender Value (INR)')}")
                    st.write(f"**Closing Date:** {target_tender.get('Closing Date')}")
                    if target_tender.get("Link"):
                        st.markdown(f"[🔗 Open Official Tender Page]({target_tender.get('Link')})")

                if target_tender.get("basic_details"):
                    with st.expander("📋 Basic Details"):
                        st.json(target_tender["basic_details"])
                if target_tender.get("fee_details") or target_tender.get("emd_fee_details"):
                    with st.expander("💰 Fee & EMD Details"):
                        st.json({"Fee": target_tender.get("fee_details"), "EMD": target_tender.get("emd_fee_details")})
                if target_tender.get("work_item_details"):
                    with st.expander("🏗️ Work Item Specifications"):
                        st.json(target_tender["work_item_details"])
                if target_tender.get("critical_dates"):
                    with st.expander("📅 Critical Dates"):
                        st.json(target_tender["critical_dates"])
                if target_tender.get("nit_documents"):
                    with st.expander("📄 Attached NIT Documents"):
                        st.table(target_tender["nit_documents"])

# TAB 4: Documents Library
elif nav == "📁 Documents Library":
    st.title("📁 Downloaded Documents Library")
    st.markdown("Browse all downloaded Notice Inviting Tender (NIT) PDFs and BOQ spreadsheet packets.")

    downloaded_tenders = [d for d in os.listdir(DOWNLOADS_DIR) if os.path.isdir(DOWNLOADS_DIR / d)]
    if not downloaded_tenders:
        st.info("No documents have been downloaded yet. Enable 'Download Attached Documents' during scrape!")
    else:
        st.markdown(f"**Found {len(downloaded_tenders)} Tender Folders**")
        for tid in downloaded_tenders:
            with st.expander(f"📁 Tender ID: {tid}"):
                t_folder = DOWNLOADS_DIR / tid
                files = [f for f in os.listdir(t_folder) if os.path.isfile(t_folder / f)]
                if files:
                    for f in files:
                        f_path = t_folder / f
                        f_size = os.path.getsize(f_path) / 1024
                        st.write(f"📄 `{f}` ({f_size:.1f} KB)")
                else:
                    st.write("Folder is empty.")
