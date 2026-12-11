import os
import sys
import json
import html
import re
import pandas as pd
import streamlit as st
from datetime import datetime
from pathlib import Path

# Add Master_Scraper root to path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from core.background_sync import get_sync_manager
from core.database import ConsIntDatabase, parse_closing_date
from core.keyword_kb import KeywordKnowledgeBase, STATE_WISE_AUTHORITIES
from core.matcher import ConsIntKeywordMatcher
from core.registry import PortalRegistry
from master_scraper import MasterScraper
from config import EXPORTS_DIR, DOWNLOADS_DIR

st.set_page_config(
    page_title="Consint Opportunities Marketplace",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Clean, light, minimalist UI styling (crisp, readable, low visual noise)
st.markdown("""
<style>
    /* Typography & Light Aesthetic */
    html, body, [class*="css"] {
        font-size: 16px;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        color: #1e293b;
    }

    /* Headings */
    h1 {
        font-size: 2.0rem !important;
        font-weight: 700 !important;
        color: #0f172a !important;
        margin: 0 0 6px 0 !important;
    }
    h2 {
        font-size: 1.5rem !important;
        font-weight: 600 !important;
        color: #1e293b !important;
        margin-top: 0.8rem !important;
    }
    h3 {
        font-size: 1.25rem !important;
        font-weight: 600 !important;
        color: #1e293b !important;
    }

    /* Metric Cards - Clean white cards with subtle border */
    div[data-testid="stMetric"] {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        padding: 16px 20px;
        border-radius: 10px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.03);
    }
    div[data-testid="stMetricLabel"] p {
        font-size: 0.95rem !important;
        font-weight: 600 !important;
        color: #64748b !important;
    }
    div[data-testid="stMetricValue"] div {
        font-size: 1.85rem !important;
        font-weight: 700 !important;
        color: #0f172a !important;
    }

    /* Clean Card Layout */
    .deal-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-left: 4px solid #3b82f6;
        border-radius: 10px;
        padding: 20px;
        margin-bottom: 16px;
        box-shadow: 0 1px 4px rgba(0,0,0,0.02);
    }
    .deal-card-target {
        border-left-color: #f59e0b !important;
        background-color: #fffdfa !important;
    }

    /* Lightweight Pills */
    .badge {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.9rem;
        margin-right: 6px;
        margin-bottom: 4px;
        vertical-align: middle;
    }
    .badge-buyer { background: #f8fafc; color: #334155; border: 1px solid #e2e8f0; }
    .badge-value { background: #f0fdf4; color: #15803d; border: 1px solid #bbf7d0; font-weight: 700; }
    .badge-emd { background: #fef3c7; color: #92400e; border: 1px solid #fde68a; font-weight: 600; }
    .badge-fee { background: #fefce8; color: #854d0e; border: 1px solid #fef08a; font-weight: 600; }
    .badge-date { background: #f8fafc; color: #334155; border: 1px solid #cbd5e1; }
    .badge-target { background: #fef3c7; color: #92400e; border: 1px solid #fde68a; font-weight: 700; }
    .badge-urgent { background: #fee2e2; color: #b91c1c; border: 1px solid #fecaca; font-weight: 700; }
    .badge-warning { background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }
    .badge-future { background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; }
    .badge-closed { background: #f1f5f9; color: #64748b; border: 1px solid #cbd5e1; }
    .badge-solution { background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; font-weight: 600; }

    /* Button Enhancements */
    div.stButton > button {
        font-size: 1.0rem !important;
        font-weight: 600 !important;
        padding: 0.5rem 1.2rem !important;
        border-radius: 6px !important;
    }
    div.stDownloadButton > button {
        font-size: 1.0rem !important;
        font-weight: 600 !important;
        padding: 0.5rem 1.1rem !important;
        border-radius: 6px !important;
    }

    /* Form Inputs */
    div[data-testid="stTextInput"] input {
        font-size: 1.0rem !important;
        padding: 8px 12px !important;
        border-radius: 6px !important;
    }

    /* Radio Tabs / Segmented Control */
    div[data-testid="stRadio"] div[role="radiogroup"] {
        gap: 12px;
    }
</style>
""", unsafe_allow_html=True)

# Helper Functions
def parse_deadline(date_str: str):
    """Calculates days left and returns (days_left, formatted_badge_label, css_class)."""
    if not date_str:
        return 999, "⏳ Check Portal", "badge-buyer"
    clean = re.sub(r'\s+', ' ', str(date_str).strip())
    dt = parse_closing_date(clean)

    if dt:
        today = datetime.now()
        days_left = (dt.date() - today.date()).days
        date_label = dt.strftime('%d %b')
        if days_left < 0:
            return days_left, f"⛔ Closed ({abs(days_left)}d ago)", "badge-closed"
        elif days_left == 0:
            return days_left, "🚨 Closes Today!", "badge-urgent"
        elif days_left <= 3:
            return days_left, f"🔥 Closes in {days_left}d ({date_label})", "badge-urgent"
        elif days_left <= 7:
            return days_left, f"⚠️ {days_left}d left ({date_label})", "badge-warning"
        else:
            return days_left, f"⏳ {days_left}d left ({date_label})", "badge-future"

    return 999, f"⏳ {clean[:16]}", "badge-buyer"

def parse_published_sort_key(tender: dict):
    """Sort key for 'Newest Published': parses diverse date formats with seen-timestamp fallback."""
    pub_dt = parse_closing_date(tender.get("published_date"))
    effective_dt = (
        pub_dt
        or parse_closing_date(tender.get("first_seen_at"))
        or parse_closing_date(tender.get("last_seen_at"))
    )
    return (
        effective_dt or datetime.min,
        1 if pub_dt is not None else 0,
        int(tender.get("id") or 0),
    )

def format_inr(val_str: str) -> str:
    """Formats numeric Indian rupee strings into readable Crores/Lakhs chips."""
    if not val_str or str(val_str).lower() in ('na', 'none', 'refer nit', 'refer notice', '0', ''):
        return "Refer Notice / NIT"
    clean = str(val_str).replace(',', '').replace('₹', '').replace('Rs.', '').replace('INR', '').strip()
    try:
        val = float(clean)
        if val <= 0:
            return "Refer Notice / NIT"
        if val >= 10000000:
            return f"₹ {val / 10000000:.2f} Cr"
        elif val >= 100000:
            return f"₹ {val / 100000:.2f} L"
        else:
            return f"₹ {val:,.0f}"
    except ValueError:
        return val_str

def format_emd(val_str: str) -> str:
    """Calculates/formats Tender247-style EMD (Earnest Money Deposit, typically 2% of Tender Value)."""
    val = parse_val_numeric(val_str)
    if val <= 0:
        return "Refer NIT / Exempted"
    emd = val * 0.02
    if emd >= 10000000:
        return f"₹ {emd / 10000000:.2f} Cr (2%)"
    elif emd >= 100000:
        return f"₹ {emd / 100000:.2f} L (2%)"
    else:
        return f"₹ {emd:,.0f} (2%)"

def matches_budget_bracket(tender_val_str: str, bracket: str) -> bool:
    """Filters tenders by Tender247-style budget tiers."""
    if bracket == "All Budgets":
        return True
    val = parse_val_numeric(tender_val_str)
    if bracket == "Micro (< ₹25 Lakhs)":
        return 0 < val < 2500000
    elif bracket == "Mid-Market (₹25L – ₹1 Cr)":
        return 2500000 <= val < 10000000
    elif bracket == "Enterprise (₹1 Cr – ₹5 Cr)":
        return 10000000 <= val < 50000000
    elif bracket == "Mega Projects (> ₹5 Cr)":
        return val >= 50000000
    elif bracket == "Refer Notice / NIT":
        return val <= 0
    return True

def matches_portal_filter(portal_name: str, p_filter: str) -> bool:
    """Filters tenders by source portal type."""
    if p_filter == "All Portals":
        return True
    p_lower = str(portal_name).lower()
    if "gem" in p_filter.lower():
        return "gem" in p_lower
    elif "cprocure" in p_filter.lower() or "cppp" in p_filter.lower():
        return "eprocure" in p_lower or "cppp" in p_lower or "central" in p_lower
    elif "railway" in p_filter.lower() or "defense" in p_filter.lower():
        return "ireps" in p_lower or "mes" in p_lower or "rail" in p_lower or "def" in p_lower
    elif "state" in p_filter.lower():
        return "delhi" in p_lower or "up" in p_lower or "maha" in p_lower or "state" in p_lower
    return p_filter.lower() in p_lower

def format_fee(fee_str: str) -> str:
    """Formats tender application fee cleanly."""
    if not fee_str or str(fee_str).strip() in ('', '0', '0.00', '0.0', 'Nil', 'nil', 'None', 'NA'):
        return "Free / Nil"
    clean = str(fee_str).strip()
    if clean.isdigit() or re.match(r'^\d+(\.\d+)?$', clean):
        return f"₹ {float(clean):,.0f}"
    return clean

def parse_val_numeric(val_str: str) -> float:
    """Returns numerical rupee value for sorting."""
    if not val_str:
        return 0.0
    clean = str(val_str).replace(',', '').replace('₹', '').replace('Rs.', '').replace('INR', '').strip()
    try:
        return float(clean)
    except ValueError:
        return 0.0

def clean_buyer_org(org_str: str):
    """Cleans government '||' hierarchy into clean buyer entity and department."""
    if not org_str:
        return "Government Entity", ""
    parts = [p.strip() for p in str(org_str).split('||') if p.strip()]
    if not parts:
        return str(org_str), ""
    issuing = parts[-1]
    parent = " > ".join(parts[:-1]) if len(parts) > 1 else ""
    return issuing, parent

def generate_pitch_summary(t: dict) -> str:
    """Generates clean text snippet for sales reps to copy and paste into Slack/Teams."""
    tid = t.get("tender_id") or t.get("ref_no") or "N/A"
    issuing, parent = clean_buyer_org(t.get("organisation_chain", ""))
    val = format_inr(t.get("tender_value", ""))
    emd = format_emd(t.get("tender_value", ""))
    fee = format_fee(t.get("tender_fee", ""))
    pub = t.get("published_date") or "N/A"
    closing = t.get("closing_date") or "Check Portal"
    opening = t.get("opening_date") or "Post-Closing"
    sol = t.get("matched_products") or "ConsInt Solutions"
    link = t.get("link", "")
    return (
        f"📌 *Tender Lead:* {t.get('title')}\n"
        f"🏢 *Buyer:* {issuing} ({parent})\n"
        f"💰 *Tender Value:* {val} | 🛡️ *EMD:* {emd} | 🏷️ *Tender Fee:* {fee}\n"
        f"📅 *Published:* {pub} | ⏳ *Closing:* {closing} | 🔓 *Opening:* {opening}\n"
        f"🎯 *Target Solution:* {sol}\n"
        f"🆔 *ID:* {tid}\n"
        f"🔗 *Portal Link:* {link}"
    )

@st.cache_resource
def get_db():
    return ConsIntDatabase()

@st.cache_resource
def get_matcher():
    return ConsIntKeywordMatcher()

@st.cache_resource
def get_kb():
    return KeywordKnowledgeBase()

@st.cache_resource
def get_registry():
    return PortalRegistry()

db = get_db()
matcher = get_matcher()
kb = get_kb()
registry = get_registry()
sync_mgr = get_sync_manager()
sync_state = sync_mgr.get_status()
kpi = db.get_kpi_stats()

total_cnt = kpi["total_tenders"]
high_cnt = kpi["matched_tenders"]
low_cnt = kpi.get("low_sim_count", 0)
target_cnt = kpi.get("target_count", 0)

# Streamlined, Simple Sidebar Navigation
with st.sidebar:
    st.title("🎯 Consint")
    st.caption("Opportunities Marketplace")
    st.markdown("---")

    nav_labels = {
        "marketplace": "🛍️ Opportunities Marketplace",
        "target": f"⭐ Target Pipeline ({target_cnt})",
        "closing": "🔥 Closing Soon (< 7 Days)",
        "explorer": "📑 Segregation & Explorer (Tender247)",
        "portals": "🌐 Portals & Health",
        "kb": "🏷️ Keyword Knowledge Base",
    }
    nav = st.radio(
        "Navigation",
        list(nav_labels.keys()),
        format_func=lambda k: nav_labels[k],
        key="main_nav",
    )

    st.markdown("---")
    st.markdown("### 🔄 Manual Portal Refresh")
    if sync_state.get("running"):
        comp = int(sync_state.get("completed", 0) or 0)
        tot = max(1, int(sync_state.get("total", 53) or 53))
        st.progress(min(1.0, comp / tot))
        st.caption(
            f"**Live:** [{comp}/{tot}] {sync_state.get('current_portal', '')}\n\n"
            f"Fetched: **{sync_state.get('fetched', 0)}** | New: **+{sync_state.get('new_tenders', 0)}**"
        )
        sb_c1, sb_c2 = st.columns(2)
        with sb_c1:
            if st.button("🔄 Refresh", use_container_width=True):
                st.rerun()
        with sb_c2:
            if st.button("⏹️ Stop", use_container_width=True):
                sync_mgr.stop_sync()
                st.toast("Background sync stopped.", icon="⏹️")
                st.rerun()
    else:
        fin = sync_state.get("finished_at") or "Manual mode"
        st.caption(f"Last Sync: `{fin}`\n\n{sync_state.get('last_message', '')}")
        if st.button("🚀 Refresh / Sync Portals", use_container_width=True, type="primary"):
            if sync_mgr.trigger_sync(force=True):
                st.toast("Portal refresh started across all 53 portals!", icon="🔄")
            else:
                st.warning(sync_mgr.get_status().get("last_message", "Sync could not be started."))
            st.rerun()

    st.markdown("---")
    st.markdown("### 🧹 Outdated Tenders")
    if st.session_state.get("cleanup_flash"):
        st.success(st.session_state.pop("cleanup_flash"))
    exp_stats = db.get_expired_summary()
    include_targets_cleanup = False
    if exp_stats["expired_targets"] > 0:
        include_targets_cleanup = st.checkbox(
            f"Include ⭐ Target Pipeline ({exp_stats['expired_targets']})",
            value=False,
            key="include_expired_targets",
        )
    deletable_expired = (
        exp_stats["expired_total"] if include_targets_cleanup else exp_stats["expired_non_target"]
    )
    st.caption(
        f"Expired closing dates: **{exp_stats['expired_total']:,}** "
        f"({deletable_expired:,} ready to remove)"
    )
    if st.button(
        f"🗑️ Remove Expired ({deletable_expired:,})",
        use_container_width=True,
        disabled=(deletable_expired == 0),
    ):
        removed = db.delete_expired_tenders(include_targets=include_targets_cleanup)
        st.cache_data.clear()
        st.session_state["cleanup_flash"] = f"Removed {removed:,} expired tender(s)."
        st.rerun()

# Clean, Breathable Main Header
st.markdown("""
<div style="margin-bottom: 16px;">
    <h1 style="font-size: 2.0rem; font-weight: 700; color: #0f172a; margin: 0 0 4px 0;">Consint Opportunities Marketplace</h1>
    <p style="font-size: 1.0rem; color: #64748b; margin: 0;">Active government and public sector tenders matched to CIPHR (Healthcare), ConsintIQ (Claims AI), and ConsintRisk (Fraud Prevention).</p>
</div>
""", unsafe_allow_html=True)

# 4 Clean, High-Contrast Metric Cards
m1, m2, m3, m4 = st.columns(4)
with m1:
    st.metric("Total Tenders", f"{total_cnt:,}")
with m2:
    st.metric("🎯 High Match Fit", f"{high_cnt}", help="Strict verified matches for CIPHR, ConsintIQ, ConsintRisk")
with m3:
    st.metric("🔍 Potential Leads", f"{low_cnt:,}", help="Broad domain leads matching healthcare/software keywords")
with m4:
    st.metric("⭐ Target Pipeline", f"{target_cnt}", help="Tenders bookmarked by sales reps for bid submission")

st.markdown("---")

def render_tender_card(t: dict, idx: int, card_type: str = "all", specs_map: dict = None):
    """Renders a clean, clear, lightweight Opportunity Card."""
    tid = t.get("tender_id") or t.get("ref_no") or "N/A"
    portal = t.get("portal_name", "")
    link = t.get("link", "")
    search_link = registry.get_search_page_url(link or "") or "https://etenders.gov.in"

    score = t.get("relevance_score", 0)
    is_m = bool(t.get("is_matched"))
    is_low = bool(t.get("is_low_similarity"))
    low_score = t.get("low_similarity_score", 0.0)
    is_target = bool(t.get("is_target", 0))
    target_notes = t.get("target_notes") or ""
    target_stage = t.get("target_stage") or "⭐ Target Lead"

    issuing_buyer, parent_buyer = clean_buyer_org(t.get("organisation_chain", ""))
    formatted_val = format_inr(t.get("tender_value", ""))
    formatted_emd = format_emd(t.get("tender_value", ""))
    formatted_fee = format_fee(t.get("tender_fee", ""))
    days_left, deadline_label, deadline_badge_cls = parse_deadline(t.get("closing_date", ""))
    published_date_str = str(t.get("published_date") or "N/A")
    closing_date_str = str(t.get("closing_date") or "Check Portal")
    opening_date_str = str(t.get("opening_date") or "Post-Closing Evaluation")

    card_class = "deal-card deal-card-target" if is_target else "deal-card"

    with st.container():
        col_main, col_action = st.columns([4.2, 1.3])

        with col_main:
            safe_title = str(t.get("title") or "Untitled Tender")
            st.markdown(f"### {idx}. {safe_title}")

            # Root Level Badges: Commercials & Schedule Dates prominently displayed (Tender247 style)
            target_badge_html = f'<span class="badge badge-target">⭐ {html.escape(target_stage)}</span>' if is_target else ''
            st.markdown(
                f'{target_badge_html}'
                f'<span class="badge badge-value">💰 <b>Tender Value:</b> {formatted_val}</span>'
                f'<span class="badge badge-emd">🛡️ <b>EMD:</b> {formatted_emd}</span>'
                f'<span class="badge badge-fee">🏷️ <b>Tender Fee:</b> {html.escape(formatted_fee)}</span>'
                f'<span class="badge {deadline_badge_cls}">⏳ <b>Closing Date:</b> {html.escape(closing_date_str)} ({deadline_label})</span>'
                f'<span class="badge badge-date">📅 <b>Published:</b> {html.escape(published_date_str)}</span>'
                f'<span class="badge badge-date">🔓 <b>Opening:</b> {html.escape(opening_date_str)}</span>'
                f'<span class="badge badge-buyer">🏢 <b>Buyer:</b> {html.escape(issuing_buyer)}</span>'
                f'<span class="badge badge-buyer">🏛️ <b>Portal:</b> {html.escape(portal)}</span>',
                unsafe_allow_html=True
            )

            st.caption(f"🆔 **Tender ID:** `{tid}` &nbsp;|&nbsp; 🏷️ **Ref:** `{t.get('ref_no') or 'N/A'}`")

            # Match Indicator
            if is_m:
                matched_prods = t.get("matched_products") or "ConsInt Solutions"
                keywords = t.get("matched_keywords_with_sim") or ", ".join(t.get("keywords_list", []))
                st.markdown(f"🎯 **Target Solution:** `{matched_prods}` &nbsp;|&nbsp; **Matched Keywords:** {keywords}")
            elif is_low:
                kw_text = t.get("low_similarity_keywords") or ", ".join(t.get("keywords_list", []))
                st.markdown(f"🔍 **Potential Lead:** `{kw_text}` &nbsp;*(Similarity: {low_score:.0f}%)*")

            if target_notes:
                st.info(f"📝 **Internal Note:** {target_notes}")

        with col_action:
            if is_m:
                st.metric("Deal Fit", f"⭐ {score}", "High Fit")
            elif is_low:
                st.metric("Keyword Fit", f"🔍 {low_score:.0f}%", "Potential")

            # 1-Click Target Bookmark Button
            btn_label = "⭐ In Target (Remove)" if is_target else "☆ Add to Target"
            btn_type = "primary" if is_target else "secondary"
            if st.button(btn_label, key=f"tgt_{t['id']}_{card_type}", type=btn_type):
                new_status = not is_target
                db.set_target_status(t["id"], new_status, notes=target_notes, stage=target_stage)
                st.toast(f"{'⭐ Added to Target!' if new_status else 'Removed from Target'}", icon="🎯")
                st.rerun()

            if link and link.startswith("http"):
                st.markdown(f"👉 [**🌐 Open Portal ↗**]({link})")

        # Expander: Details, Scope, Documents & Notes
        with st.expander(f"📄 View Scope of Work, Documents & CRM Strategy ({tid})", expanded=False):
            # CRM Section
            crm1, crm2, crm3 = st.columns([1.5, 3, 1])
            with crm1:
                stages = ["⭐ Target Lead", "🔍 Evaluating Scope", "📝 Bid in Preparation", "📤 Bid Submitted", "⏸️ On Hold / Dropped"]
                default_idx = stages.index(target_stage) if target_stage in stages else 0
                chosen_stage = st.selectbox("Pipeline Stage", stages, index=default_idx, key=f"stg_{t['id']}_{card_type}")
            with crm2:
                notes_val = st.text_input("Internal Strategy Note", value=target_notes, key=f"note_{t['id']}_{card_type}", placeholder="e.g. Budget approved, Assigned to Rahul, EOI due Dec 12...")
            with crm3:
                st.write("")
                st.write("")
                if st.button("💾 Save", key=f"save_{t['id']}_{card_type}"):
                    db.set_target_status(t["id"], is_target=True, notes=notes_val, stage=chosen_stage)
                    st.toast("Pipeline updated!", icon="✅")
                    st.rerun()

            st.markdown("---")
            st.markdown("##### 📋 Quick Pitch (Copy & Share to Slack/Teams)")
            st.code(generate_pitch_summary(t), language="markdown")

            st.markdown("---")

            # Deep specifications
            specs = specs_map.get(t["id"]) if specs_map is not None else db.get_tender_specs(t["id"])
            if specs:
                sub1, sub2, sub3 = st.tabs(["🏗️ Scope of Work", "💰 Budget & Fees", "📄 Attached Files"])
                with sub1:
                    if specs.get("basic_details"):
                        st.json(specs.get("basic_details"))
                    if specs.get("work_items"):
                        st.json(specs.get("work_items"))
                with sub2:
                    st.json({"Application Fee": specs.get("fee_details"), "EMD Deposit": specs.get("emd_details")})
                with sub3:
                    nit = specs.get("nit_documents", [])
                    work = specs.get("work_documents", [])
                    if nit or work:
                        if nit: st.table(nit)
                        if work: st.table(work)
                    else:
                        st.caption("No attached files listed.")
            else:
                act_c1, act_c2 = st.columns([3, 1])
                with act_c1:
                    st.caption("Government portal links expire after 15–20 minutes. Click to refresh the active session.")
                with act_c2:
                    if st.button("🔄 Refresh Session", key=f"relive_{t['id']}_{card_type}"):
                        with st.spinner("Connecting to official portal..."):
                            try:
                                from core.session_reliever import relive_tender_session
                                res = relive_tender_session(
                                    portal_url=t.get("link") or search_link,
                                    pattern="NIC_GePNIC",
                                    tender_id=tid,
                                    ref_no=t.get("ref_no", ""),
                                    tender_db_id=t["id"]
                                )
                                if res.get("success"):
                                    st.success("Session refreshed!")
                                    st.rerun()
                                else:
                                    st.error(f"Error: {res.get('error')}")
                            except Exception as e:
                                st.error(f"Session refresh failed: {e}")

        st.markdown("---")

@st.cache_data(ttl=30, show_spinner=False)
def _build_export_bytes(rows_json: str):
    import io
    rows = json.loads(rows_json)
    df_export = pd.DataFrame(rows)
    csv_b = df_export.to_csv(index=False).encode("utf-8")
    excel_buffer = io.BytesIO()
    df_export.to_excel(excel_buffer, index=False, engine="openpyxl")
    return csv_b, excel_buffer.getvalue(), rows_json.encode("utf-8")


def render_export_buttons(data_list: list, filename_prefix: str):
    """Renders clean export buttons without blocking every page render."""
    if not data_list:
        return
    with st.expander(f"📥 Export Opportunities ({len(data_list)} records)", expanded=False):
        if st.button("Prepare Export Files", key=f"prep_{filename_prefix}_{len(data_list)}"):
            st.session_state[f"export_ready_{filename_prefix}"] = len(data_list)
        if st.session_state.get(f"export_ready_{filename_prefix}") == len(data_list):
            csv_b, xlsx_b, json_b = _build_export_bytes(json.dumps(data_list, default=str))
            c1, c2, c3 = st.columns(3)
            with c1:
                st.download_button("📥 Download as CSV", csv_b, f"{filename_prefix}.csv", "text/csv", key=f"dl_csv_{filename_prefix}")
            with c2:
                st.download_button("📊 Download as Excel (.xlsx)", xlsx_b, f"{filename_prefix}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"dl_xlsx_{filename_prefix}")
            with c3:
                st.download_button("📋 Download as JSON", json_b, f"{filename_prefix}.json", "application/json", key=f"dl_json_{filename_prefix}")


# VIEW 1: UNIFIED OPPORTUNITIES MARKETPLACE (INTEGRATED ALL, HIGH MATCH & LOW MATCH)
if nav == "marketplace":
    # INTEGRATED SEGMENTED FILTER AT TOP
    st.markdown("### 🛍️ Opportunities Feed")

    seg_labels = {
        "all": f"All Opportunities ({total_cnt:,})",
        "high": f"🎯 High Match ({high_cnt})",
        "low": f"🔍 Potential Leads ({low_cnt:,})",
        "target": f"⭐ Target Pipeline ({target_cnt})",
    }
    seg_choice = st.radio(
        "Opportunity Segment",
        ["all", "high", "low", "target"],
        format_func=lambda k: seg_labels[k],
        horizontal=True,
        key="marketplace_segment",
    )

    # Clean Filter Bar with Tender247-Style Segregation & Facets
    f1, f2, f3, f4, f5 = st.columns([2.2, 1.2, 1.2, 1.1, 1.3])
    with f1:
        search_kw = st.text_input("Search opportunities", placeholder="Search title, buyer organization, portal, or tender ID...", label_visibility="collapsed")
    with f2:
        sol_choice = st.selectbox(
            "Solution",
            ["All Solutions", "Healthcare (CIPHR)", "Claims AI (ConsintIQ)", "Fraud & Risk (ConsintRisk)", "DocInsight (IDP / OCR)"],
            label_visibility="collapsed"
        )
    with f3:
        budget_choice = st.selectbox(
            "Budget Bracket",
            ["All Budgets", "Micro (< ₹25 Lakhs)", "Mid-Market (₹25L – ₹1 Cr)", "Enterprise (₹1 Cr – ₹5 Cr)", "Mega Projects (> ₹5 Cr)", "Refer Notice / NIT"],
            label_visibility="collapsed"
        )
    with f4:
        portal_choice = st.selectbox(
            "Portal",
            ["All Portals", "eProcure CPPP", "GeM Portal", "Railways / Defense", "State Portals"],
            label_visibility="collapsed"
        )
    with f5:
        sort_opt = st.selectbox(
            "Sort",
            ["⏳ Closing Soonest", "📅 Newest Published", "💰 Budget: High to Low", "💸 Budget: Low to High", "⭐ Match Fit", "🏢 Buyer Name (A-Z)"],
            label_visibility="collapsed"
        )

    # Data Retrieval based on Integrated Segment
    if seg_choice == "high":
        prod_map = {
            "All Solutions": "All Products",
            "Healthcare (CIPHR)": "CIPHR",
            "Claims AI (ConsintIQ)": "ConsintIQ",
            "Fraud & Risk (ConsintRisk)": "ConsintRisk",
            "DocInsight (IDP / OCR)": "DocInsight",
        }
        tenders_data = db.get_matched_tenders(
            product=prod_map[sol_choice],
            search_query=search_kw,
            limit=350
        )
    elif seg_choice == "low":
        tenders_data = db.get_low_similarity_tenders(
            search_query=search_kw,
            limit=350
        )
    elif seg_choice == "target":
        tenders_data = db.get_target_tenders(
            search_query=search_kw,
            limit=350
        )
    else:
        # All Opportunities
        tenders_data = db.get_all_tenders(
            search_query=search_kw,
            limit=600
        )

    # Filter by Solution (for All & Potential Leads)
    if sol_choice != "All Solutions" and seg_choice != "high":
        prod_code_map = {
            "Healthcare (CIPHR)": "CIPHR",
            "Claims AI (ConsintIQ)": "ConsintIQ",
            "Fraud & Risk (ConsintRisk)": "ConsintRisk",
            "DocInsight (IDP / OCR)": "DocInsight",
        }
        code = prod_code_map.get(sol_choice, "")
        if code:
            tenders_data = [t for t in tenders_data if code in (t.get("matched_products") or "")]

    # Budget Bracket Filter (Tender247 Value Segregation)
    if budget_choice != "All Budgets":
        tenders_data = [t for t in tenders_data if matches_budget_bracket(t.get("tender_value", ""), budget_choice)]

    # Portal / Authority Filter (Tender247 Portal Segregation)
    if portal_choice != "All Portals":
        tenders_data = [t for t in tenders_data if matches_portal_filter(t.get("portal_name") or t.get("portal") or "", portal_choice)]

    # Sorting (Tender247 multi-angle)
    if sort_opt == "⏳ Closing Soonest":
        tenders_data.sort(key=lambda x: parse_deadline(x.get("closing_date", ""))[0])
    elif sort_opt == "📅 Newest Published":
        tenders_data.sort(key=parse_published_sort_key, reverse=True)
    elif sort_opt == "💰 Budget: High to Low":
        tenders_data.sort(key=lambda x: parse_val_numeric(x.get("tender_value", "")), reverse=True)
    elif sort_opt == "💸 Budget: Low to High":
        tenders_data.sort(key=lambda x: (parse_val_numeric(x.get("tender_value", "")) <= 0, parse_val_numeric(x.get("tender_value", ""))))
    elif sort_opt == "⭐ Match Fit":
        tenders_data.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)
    elif sort_opt == "🏢 Buyer Name (A-Z)":
        tenders_data.sort(key=lambda x: str(clean_buyer_org(x.get("organisation_chain", ""))[0]).lower())

    page_size = 25
    total_filtered = len(tenders_data)
    total_pages = max(1, (total_filtered + page_size - 1) // page_size)
    pg_key = f"mkt_page_{seg_choice}"
    if pg_key not in st.session_state:
        st.session_state[pg_key] = 1
    current_pg = min(max(1, int(st.session_state[pg_key])), total_pages)

    cap_c1, cap_c2 = st.columns([3, 1.5])
    with cap_c1:
        st.caption(f"Showing **{total_filtered}** opportunities (Page **{current_pg}** of **{total_pages}**)")
    with cap_c2:
        if total_pages > 1:
            current_pg = st.number_input(
                "Page",
                min_value=1,
                max_value=total_pages,
                value=current_pg,
                step=1,
                key=f"page_input_{seg_choice}",
                label_visibility="collapsed",
            )
            st.session_state[pg_key] = current_pg

    if not tenders_data:
        st.info("No tenders matched your current segment or search filters.")
    else:
        start_i = (current_pg - 1) * page_size
        page_slice = tenders_data[start_i:start_i + page_size]
        specs_map = db.get_tender_specs_batch([t["id"] for t in page_slice])
        for idx, t in enumerate(page_slice, start_i + 1):
            render_tender_card(t, idx, card_type="marketplace", specs_map=specs_map)
        render_export_buttons(tenders_data, "consint_marketplace_opportunities")

# VIEW 2: DEDICATED TARGET PIPELINE (CRM VIEW)
elif nav == "target":
    st.subheader("⭐ Target Pipeline & CRM")
    st.markdown("Your active sales pipeline of bookmarked government tenders categorized by deal stage.")

    target_tenders = db.get_target_tenders(limit=300)

    stage_counts = {"⭐ Target Lead": 0, "🔍 Evaluating Scope": 0, "📝 Bid in Preparation": 0, "📤 Bid Submitted": 0, "⏸️ On Hold / Dropped": 0}
    for t in target_tenders:
        s = t.get("target_stage") or "⭐ Target Lead"
        stage_counts[s] = stage_counts.get(s, 0) + 1

    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric("Total in Pipeline", len(target_tenders))
    p2.metric("⭐ Leads", stage_counts.get("⭐ Target Lead", 0))
    p3.metric("🔍 Evaluating", stage_counts.get("🔍 Evaluating Scope", 0))
    p4.metric("📝 In Preparation", stage_counts.get("📝 Bid in Preparation", 0))
    p5.metric("📤 Submitted", stage_counts.get("📤 Bid Submitted", 0))

    st.markdown("---")

    filter_c1, filter_c2 = st.columns([2.5, 1.5])
    with filter_c1:
        search_target = st.text_input("Search Target Pipeline...", "", placeholder="Search title, department, notes, or ID...")
    with filter_c2:
        stage_filter = st.selectbox("Stage", ["All Stages"] + list(stage_counts.keys()))

    if search_target:
        st_low = search_target.lower()
        target_tenders = [
            t for t in target_tenders
            if st_low in t.get("title", "").lower()
            or st_low in t.get("organisation_chain", "").lower()
            or st_low in t.get("target_notes", "").lower()
            or st_low in t.get("tender_id", "").lower()
        ]

    if stage_filter != "All Stages":
        target_tenders = [t for t in target_tenders if (t.get("target_stage") or "⭐ Target Lead") == stage_filter]

    st.caption(f"Showing **{len(target_tenders)}** target opportunities")

    if not target_tenders:
        st.info("No tenders in this target stage. Bookmark tenders from the Marketplace to track them here!")
    else:
        for idx, t in enumerate(target_tenders, 1):
            render_tender_card(t, idx, card_type="pipeline")
        render_export_buttons(target_tenders, "consint_target_pipeline")

# VIEW 3: URGENT CLOSING SOON (< 7 DAYS)
elif nav == "closing":
    st.subheader("🔥 Urgent: Tenders Closing Within 7 Days")
    st.markdown("Time-sensitive tenders requiring immediate qualification and bid decision.")

    all_tenders = db.get_all_tenders(limit=600)
    urgent_tenders = [t for t in all_tenders if 0 <= parse_deadline(t.get("closing_date", ""))[0] <= 7]
    urgent_tenders.sort(key=lambda x: parse_deadline(x.get("closing_date", ""))[0])

    st.caption(f"Found **{len(urgent_tenders)}** tenders closing in the next 7 days")

    if not urgent_tenders:
        st.success("🎉 No active tenders are closing within the next 7 days. Your bid schedule is clear!")
    else:
        for idx, t in enumerate(urgent_tenders, 1):
            render_tender_card(t, idx, card_type="urgent")
        render_export_buttons(urgent_tenders, "consint_urgent_closing_soon")

# VIEW 4: SEGREGATION & EXPLORER (TENDER247 MODEL)
elif nav == "explorer":
    st.subheader("📑 Tender Segregation & Market Explorer (Tender247 Architecture)")
    st.markdown("Multi-dimensional classification of tenders by **Budget Scale**, **Solution Vertical**, **Buyer Hierarchy**, and **Timeline Urgency**.")

    all_tenders = db.get_all_tenders(limit=800)

    # 1. Tender247 Value Segregation
    st.markdown("### 1. Tenders by Value Bracket (Budget Scale)")
    v_micro = [t for t in all_tenders if matches_budget_bracket(t.get("tender_value", ""), "Micro (< ₹25 Lakhs)")]
    v_mid = [t for t in all_tenders if matches_budget_bracket(t.get("tender_value", ""), "Mid-Market (₹25L – ₹1 Cr)")]
    v_ent = [t for t in all_tenders if matches_budget_bracket(t.get("tender_value", ""), "Enterprise (₹1 Cr – ₹5 Cr)")]
    v_mega = [t for t in all_tenders if matches_budget_bracket(t.get("tender_value", ""), "Mega Projects (> ₹5 Cr)")]
    v_nit = [t for t in all_tenders if matches_budget_bracket(t.get("tender_value", ""), "Refer Notice / NIT")]

    vb1, vb2, vb3, vb4, vb5 = st.columns(5)
    vb1.metric("Micro (< ₹25L)", f"{len(v_micro):,}")
    vb2.metric("Mid-Market (₹25L-1Cr)", f"{len(v_mid):,}")
    vb3.metric("Enterprise (₹1Cr-5Cr)", f"{len(v_ent):,}")
    vb4.metric("Mega (> ₹5Cr)", f"{len(v_mega):,}")
    vb5.metric("Refer NIT / Unpriced", f"{len(v_nit):,}")

    st.markdown("---")

    # 2. Tender247 Sector / Solution Vertical Segregation
    st.markdown("### 2. Tenders by Sector & Product Solution")
    sec_c1, sec_c2 = st.columns(2)
    with sec_c1:
        ciphr_tenders = [t for t in all_tenders if "CIPHR" in (t.get("matched_products") or "")]
        iq_tenders = [t for t in all_tenders if "ConsintIQ" in (t.get("matched_products") or "")]
        risk_tenders = [t for t in all_tenders if "ConsintRisk" in (t.get("matched_products") or "")]
        other_tenders = [t for t in all_tenders if not any(p in (t.get("matched_products") or "") for p in ["CIPHR", "ConsintIQ", "ConsintRisk"])]

        sec_df = pd.DataFrame([
            {"Sector / Solution Vertical": "🏥 Healthcare IT & Systems (CIPHR)", "Tender Count": len(ciphr_tenders), "Focus": "LIMS, HIMS, EMR, PACS, Telemedicine"},
            {"Sector / Solution Vertical": "📑 Claims AI & Underwriting (ConsintIQ)", "Tender Count": len(iq_tenders), "Focus": "Claims processing, OCR, Medical billing"},
            {"Sector / Solution Vertical": "🛡️ Fraud Detection & Audit (ConsintRisk)", "Tender Count": len(risk_tenders), "Focus": "Anomaly detection, Anti-fraud, Audit"},
            {"Sector / Solution Vertical": "💻 General IT & Digital Platforms", "Tender Count": len(other_tenders), "Focus": "App dev, Cloud, Database, Infra"}
        ])
        st.dataframe(sec_df, use_container_width=True, hide_index=True)

    with sec_c2:
        st.markdown("##### Distribution by Sector")
        chart_data = pd.Series({
            "CIPHR (Health)": len(ciphr_tenders),
            "ConsintIQ (Claims)": len(iq_tenders),
            "ConsintRisk (Fraud)": len(risk_tenders),
            "General IT": len(other_tenders)
        })
        st.bar_chart(chart_data)

    st.markdown("---")

    # 3. Tender247 Buyer Hierarchy & Portal Coverage
    st.markdown("### 3. Tenders by Buyer Hierarchy & Source Portal")
    b_c1, b_c2 = st.columns(2)
    with b_c1:
        portals_series = pd.Series([t.get("portal_name") or t.get("portal") or "Unknown" for t in all_tenders]).value_counts().head(8)
        st.markdown("##### Top 8 Source Portals")
        if not portals_series.empty:
            st.bar_chart(portals_series)
        else:
            st.info("No portal data available yet.")

    with b_c2:
        buyers_series = pd.Series([clean_buyer_org(t.get("organisation_chain", ""))[0] for t in all_tenders if t.get("organisation_chain")]).value_counts().head(8)
        st.markdown("##### Top 8 Issuing Buyer Authorities")
        if not buyers_series.empty:
            st.bar_chart(buyers_series)
        else:
            st.info("No buyer data available yet.")

    st.markdown("---")

    # 4. Tender247 Architecture Blueprint
    with st.expander("📘 Tender247 Segregation & Sorting Methodology Reference", expanded=False):
        st.markdown("""
        | Tender247 Dimension | How Tender247 Does It | How Consint Marketplace Implements It |
        | :--- | :--- | :--- |
        | **Geographical** | Tenders by State & City | Portal origin mapping (State portals, Central CPPP, GeM) |
        | **Buyer / Authority** | Tenders by Central / State / PSU / ULBs | Cleaned buyer hierarchy with 2-level parent/issuing agency badge |
        | **Sector Vertical** | Tenders by Sector & Product | High-confidence matching into CIPHR, ConsintIQ, ConsintRisk |
        | **Budget / Financials** | Tender Value + EMD + Form Fee | Formatted INR (Cr/Lakh) + 2% standard EMD badge + Nil/Fee badge |
        | **Urgency / Timeline** | Ending soon, Recently added | Color-coded countdown badges (🚨 Today, 🔥 3d, ⚠️ 7d) |
        | **Sorting Modes** | Closing Soon, Value, Relevance, Date | 6-mode multi-angle sorting matching sales qualification strategy |
        """)

# VIEW 5: PORTALS & HEALTH
elif nav == "portals":
    st.subheader("🌐 Official Government Portals Coverage & Diagnostics")
    st.markdown("Live audit breakdown of all **53 government & PSU tender portals**: operational status, extracted volume, and exact root cause for non-working portals.")

    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
        SELECT portal_id, portal_name, url, pattern, status, error_message, tenders_extracted, matches_found, execution_seconds, audited_at
        FROM portal_scrape_audit
        ORDER BY id DESC
        """)
        rows = [dict(r) for r in cursor.fetchall()]

    if not rows:
        st.info("No audit logs recorded yet. Use '🚀 Fetch Latest Portals' in the sidebar to run an audit scan.")
    else:
        latest_audit = {}
        for r in rows:
            if r["portal_name"] not in latest_audit:
                latest_audit[r["portal_name"]] = r

        audit_list = sorted(latest_audit.values(), key=lambda x: x["portal_name"])
        operational_list = [a for a in audit_list if a["status"] == "PASS"]
        failed_list = [a for a in audit_list if a["status"] != "PASS"]
        last_audited = max((str(a.get("audited_at") or "") for a in audit_list), default="N/A")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Portals Audited", len(audit_list))
        c2.metric("✅ Operational", len(operational_list))
        c3.metric("❌ Not Working", len(failed_list))
        c4.metric("Last Audit Timestamp", last_audited[:16] if last_audited else "N/A")

        st.markdown("---")
        ph_tab1, ph_tab2, ph_tab3 = st.tabs([
            f"✅ Operational Websites ({len(operational_list)})",
            f"❌ Not Working & Failure Reasons ({len(failed_list)})",
            f"📋 All Portals ({len(audit_list)})"
        ])

        with ph_tab1:
            st.caption("Portals that responded cleanly during the latest audit.")
            op_rows = [
                {
                    "#": idx,
                    "Portal / State Name": a["portal_name"],
                    "Pattern": a["pattern"],
                    "Official URL": a["url"],
                    "Tenders Found": a.get("tenders_extracted", 0),
                    "Matches Found": a.get("matches_found", 0),
                    "Duration": f"{a.get('execution_seconds', 0.0)}s",
                    "Note": a.get("error_message") or "Active tenders extracted",
                    "Audited At": a.get("audited_at", ""),
                }
                for idx, a in enumerate(operational_list, 1)
            ]
            st.dataframe(pd.DataFrame(op_rows), use_container_width=True, hide_index=True)

        with ph_tab2:
            if not failed_list:
                st.success("All audited portals are operational!")
            else:
                rc1, rc2 = st.columns([2, 4])
                with rc1:
                    if st.button("🔄 Retry Failed Portals Only", type="primary", use_container_width=True):
                        try:
                            from run_all_portals_audit import run_comprehensive_audit
                            with st.spinner(f"Re-testing {len(failed_list)} failed portals..."):
                                run_comprehensive_audit(limit_per_portal=3, resume=True, retry_failed=True)
                            st.success("Failed portals re-audit complete!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Failed portals re-audit error: {e}")
                with rc2:
                    st.caption("Exact recorded error reasons for every portal that failed during the latest audit.")
                reason_counts = {}
                for a in failed_list:
                    reason = a.get("error_message") or "Unknown error"
                    reason_counts[reason] = reason_counts.get(reason, 0) + 1
                st.markdown("##### Failure Reason Summary")
                st.dataframe(
                    pd.DataFrame([
                        {"Actual Failure Reason": r, "Portal Count": cnt}
                        for r, cnt in sorted(reason_counts.items(), key=lambda x: -x[1])
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )

                st.markdown("##### Non-Working Portals & Exact Reasons")
                fail_rows = [
                    {
                        "#": idx,
                        "Portal / State Name": a["portal_name"],
                        "Pattern": a["pattern"],
                        "Official URL": a["url"],
                        "Actual Failure Reason": a.get("error_message") or "Unknown error",
                        "Duration": f"{a.get('execution_seconds', 0.0)}s",
                        "Audited At": a.get("audited_at", ""),
                    }
                    for idx, a in enumerate(failed_list, 1)
                ]
                st.dataframe(pd.DataFrame(fail_rows), use_container_width=True, hide_index=True)

        with ph_tab3:
            p_search = st.text_input("Filter all portals", "", placeholder="Search portal name, URL, pattern, or failure reason...", label_visibility="collapsed")
            all_rows = []
            for idx, a in enumerate(audit_list, 1):
                reason_txt = a.get("error_message") or ("Active tenders extracted" if a["status"] == "PASS" else "Unknown error")
                if p_search:
                    pq = p_search.lower()
                    if pq not in a["portal_name"].lower() and pq not in a["url"].lower() and pq not in a["pattern"].lower() and pq not in reason_txt.lower():
                        continue
                all_rows.append({
                    "#": idx,
                    "Portal / State Name": a["portal_name"],
                    "Status": "✅ Operational" if a["status"] == "PASS" else "❌ Not Working",
                    "Pattern": a["pattern"],
                    "Official URL": a["url"],
                    "Tenders Found": a.get("tenders_extracted", 0),
                    "Matches Found": a.get("matches_found", 0),
                    "Actual Reason / Notes": reason_txt,
                    "Duration": f"{a.get('execution_seconds', 0.0)}s",
                })
            st.dataframe(pd.DataFrame(all_rows), use_container_width=True, hide_index=True)

# VIEW 6: KEYWORD KNOWLEDGE BASE (3-LAYER PAN-INDIA MASTER + LIVE EDITOR)
elif nav == "kb":
    st.subheader("🏷️ PAN-India Keyword & Authority Knowledge Base")
    st.markdown(
        "Three-layer reusable intelligence database powering **Layer 1 (Authority Discovery)**, "
        "**Layer 2 (Tender Discovery & Lifecycle)**, and **Layer 3 (Scope & Product Mapping)** across Central, State, PSU, and Global portals."
    )

    kb_stats = kb.get_stats()
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Layer 3 Scope Keywords", f"{kb_stats['scope_keywords']:,}", f"+{kb_stats['custom_keywords']} Custom")
    k2.metric("Layer 1 Authorities", f"{kb_stats['authorities']}", "Central + 28 States + 8 UTs")
    k3.metric("Layer 2 Tender Signals", f"{kb_stats['tender_types']}", "RFP / EOI / GeM / Lifecycle")
    k4.metric("Business Verticals", f"{kb_stats['category_mappings']}", "Mapped Categories")
    k5.metric("Boolean Search Strings", f"{kb_stats['boolean_queries']}", "Automated Queries")

    if st.session_state.get("kb_flash"):
        st.success(st.session_state.pop("kb_flash"))

    # --------------------------------------------------------------------------
    # ADD TO KNOWLEDGE BASE (LIVE UI EDITOR)
    # --------------------------------------------------------------------------
    with st.expander("➕ Add New Keyword, Authority, or Boolean Query to Knowledge Base", expanded=True):
        add_tab1, add_tab2, add_tab3 = st.tabs([
            "🎯 Add Scope Keyword (Layer 3)",
            "🏛️ Add Authority / State Alias (Layer 1)",
            "📄 Add Tender Signal / Boolean Query"
        ])

        with add_tab1:
            with st.form("kb_add_scope_kw_form", clear_on_submit=True):
                c1, c2, c3 = st.columns([2.2, 1.5, 1.3])
                with c1:
                    new_kw = st.text_input("Keyword or Phrase *", placeholder="e.g. ABDM Sandbox Integration, Claims Adjudication AI")
                with c2:
                    new_cat = st.selectbox(
                        "Category",
                        [
                            "Healthcare IT & Digital Health",
                            "AI, ML & Automation",
                            "Insurance, Claims & Fraud Analytics",
                            "Healthcare Infrastructure & Systems",
                            "General / Custom"
                        ]
                    )
                with c3:
                    new_prod = st.selectbox(
                        "Target Product",
                        ["CIPHR", "ConsintIQ", "ConsintRisk", "DocInsight", "Cross-cutting"]
                    )

                c4, c5, c6, c7 = st.columns([1.1, 1.1, 1.2, 1.6])
                with c4:
                    new_match = st.selectbox("Match Mode", ["phrase", "acronym"])
                with c5:
                    new_tier = st.selectbox("Priority Tier", [1, 2, 3], index=0)
                with c6:
                    new_use_case = st.text_input("Use Case Tag", value="CUSTOM")
                with c7:
                    new_req = st.text_input("Require Any Context (optional, | separated)", placeholder="e.g. health|hospital|software")

                sync_ungm = st.checkbox("Also sync this keyword to UNGM Marketplace Knowledge Base (Port 8504)", value=True)
                submitted_kw = st.form_submit_button("➕ Add Keyword to Knowledge Base", type="primary")

                if submitted_kw:
                    if not new_kw.strip():
                        st.error("Please enter a keyword or phrase.")
                    else:
                        res = kb.add_keyword(
                            keyword=new_kw,
                            category=new_cat,
                            product=new_prod,
                            use_case=new_use_case or "CUSTOM",
                            tier=int(new_tier),
                            match_type=new_match,
                            require_any=new_req,
                            source="Custom"
                        )
                        if res.get("success"):
                            if sync_ungm and (BASE_DIR.parent / "UNGM").exists():
                                try:
                                    ungm_custom_path = BASE_DIR.parent / "UNGM" / "ungm_custom_keywords.json"
                                    existing_ungm = []
                                    if ungm_custom_path.exists():
                                        with open(ungm_custom_path, "r", encoding="utf-8") as uf:
                                            existing_ungm = json.load(uf)
                                    existing_ungm = [u for u in existing_ungm if str(u.get("keyword", "")).strip().lower() != new_kw.strip().lower()]
                                    prod_label_map = {
                                        "CIPHR": "🏥 CIPHR (Healthcare IT)",
                                        "ConsintIQ": "📑 ConsintIQ (Claims Automation)",
                                        "ConsintRisk": "🛡️ ConsintRisk (Fraud & Risk)",
                                        "DocInsight": "📄 DocInsight (Document AI)",
                                        "Cross-cutting": "🤖 Agentic AI & Analytics",
                                    }
                                    existing_ungm.append({
                                        "keyword": new_kw.strip(),
                                        "acronym": new_kw.strip(),
                                        "product": prod_label_map.get(new_prod, "🤖 Agentic AI & Analytics"),
                                        "tier": int(new_tier),
                                        "is_acronym": new_match == "acronym",
                                    })
                                    with open(ungm_custom_path, "w", encoding="utf-8") as uf:
                                        json.dump(existing_ungm, uf, indent=2, ensure_ascii=False)
                                except Exception:
                                    pass
                            matcher.load_rules()
                            st.session_state["kb_flash"] = f"Keyword '{res['keyword']}' {res['action']} in Knowledge Base and active matcher reloaded!"
                            st.rerun()
                        else:
                            st.error(res.get("message", "Failed to add keyword."))

        with add_tab2:
            with st.form("kb_add_auth_form", clear_on_submit=True):
                a1, a2, a3 = st.columns([1.4, 1.3, 1.5])
                with a1:
                    auth_grp = st.selectbox(
                        "Authority Group",
                        [
                            "State / UT Authority Discovery",
                            "Central Ministry / Department",
                            "Central Health Authority",
                            "Central Health Schemes",
                            "Central Hospitals / Institutions",
                            "Custom Authority"
                        ]
                    )
                with a2:
                    state_options = ["Central / PAN-India"] + [s["state_or_ut"] for s in STATE_WISE_AUTHORITIES]
                    auth_state = st.selectbox("State / UT", state_options)
                with a3:
                    auth_entity = st.text_input("Official Entity / Authority Name *", placeholder="e.g. Tamil Nadu Medical Services Corp")

                auth_aliases = st.text_input("Discovery Aliases (comma-separated) *", placeholder="e.g. TNMSC, Tamil Nadu MSC, TN Medical Supplies")
                submitted_auth = st.form_submit_button("➕ Add Authority to Knowledge Base", type="primary")
                if submitted_auth:
                    res = kb.add_authority(auth_grp, auth_state, auth_entity, auth_aliases, source="Custom")
                    if res.get("success"):
                        matcher.load_rules()
                        st.session_state["kb_flash"] = f"Authority '{res['entity_name']}' added to Layer 1 Knowledge Base!"
                        st.rerun()
                    else:
                        st.error(res.get("message", "Could not add authority."))

        with add_tab3:
            col_t2, col_bool = st.columns(2)
            with col_t2:
                with st.form("kb_add_tender_type_form", clear_on_submit=True):
                    st.markdown("**Add Layer 2 Tender Signal**")
                    tt_kw = st.text_input("Tender / Lifecycle Term *", placeholder="e.g. Pre-Qualification, Turnkey Bid, Addendum")
                    tt_sub = st.selectbox("Signal Type", ["General Procurement Identification", "Lifecycle / Amendment Detection", "Custom Procurement Signal"])
                    if st.form_submit_button("➕ Add Tender Signal"):
                        res = kb.add_tender_type(tt_kw, tt_sub)
                        if res.get("success"):
                            matcher.load_rules()
                            st.session_state["kb_flash"] = f"Tender signal '{res['keyword']}' added!"
                            st.rerun()
                        else:
                            st.error(res.get("message", "Invalid input."))
            with col_bool:
                with st.form("kb_add_bool_form", clear_on_submit=True):
                    st.markdown("**Add Boolean Search String**")
                    b_name = st.text_input("Search String Name *", placeholder="e.g. Search string 5 – Diagnostics PACS/LIMS")
                    b_cat = st.text_input("Category", value="Diagnostics & Lab IT")
                    b_query = st.text_area("Boolean Query *", height=70, placeholder='("AIIMS" OR "NHM") AND ("RFP" OR "Tender") AND ("LIMS" OR "PACS")')
                    if st.form_submit_button("➕ Add Boolean Query"):
                        res = kb.add_boolean_query(b_name, b_cat, b_query)
                        if res.get("success"):
                            st.session_state["kb_flash"] = f"Boolean query '{res['name']}' added!"
                            st.rerun()
                        else:
                            st.error(res.get("message", "Invalid input."))

    # Re-evaluate button so newly added keywords immediately score existing tenders
    re_col1, re_col2 = st.columns([2.5, 4])
    with re_col1:
        if st.button("🔄 Re-evaluate Existing Tenders with Updated Keywords", use_container_width=True):
            try:
                matcher.load_rules()
                with st.spinner("Re-scoring stored tenders against updated Knowledge Base..."):
                    with db.get_connection() as conn:
                        rows = [dict(r) for r in conn.execute("SELECT * FROM tenders").fetchall()]
                    specs_by_id = db.get_tender_specs_batch([r["id"] for r in rows])
                    updated_matches = 0
                    with db.get_connection() as conn:
                        c = conn.cursor()
                        for t in rows:
                            t_eval_dict = {
                                "Title": t.get("title", ""),
                                "Organisation Chain": t.get("organisation_chain", ""),
                                "work_item_details": {"Title": t.get("title", "")}
                            }
                            specs = specs_by_id.get(t["id"])
                            if specs:
                                t_eval_dict["work_item_details"] = specs.get("work_items", {})
                                t_eval_dict["covers"] = specs.get("covers", [])
                                t_eval_dict["nit_documents"] = specs.get("nit_documents", [])
                            evaluation = matcher.evaluate_tender(t_eval_dict)
                            is_now_matched = 1 if evaluation["is_matched"] else 0
                            if is_now_matched:
                                updated_matches += 1
                            is_low_sim = 1 if evaluation.get("is_low_similarity") else 0
                            low_sim_score = evaluation.get("low_similarity_score", 0.0)
                            low_sim_kw = ", ".join(evaluation.get("low_similarity_tags", []))
                            c.execute("""
                            UPDATE tenders SET
                                is_matched = ?, is_low_similarity = ?, low_similarity_score = ?,
                                low_similarity_keywords = ?, relevance_score = ?, highest_tier = ?, products_json = ?
                            WHERE id = ?
                            """, (
                                is_now_matched, is_low_sim, low_sim_score, low_sim_kw,
                                evaluation["relevance_score"], evaluation["highest_tier"],
                                json.dumps(evaluation["products"]), t["id"]
                            ))
                            c.execute("DELETE FROM tender_matches WHERE tender_id_ref = ?", (t["id"],))
                            if is_now_matched:
                                for m in evaluation["matched_records"]:
                                    c.execute("""
                                    INSERT INTO tender_matches (
                                        tender_id_ref, product, tier, keyword, match_type, matched_field,
                                        similarity_score, matched_segment, weight
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                    """, (
                                        t["id"], m["product"], m["tier"], m["keyword"], m["match_type"],
                                        m["matched_field"], m.get("similarity_score", 100.0),
                                        m.get("matched_segment", ""), m.get("contribution", 0.0)
                                    ))
                        conn.commit()
                st.success(f"Re-evaluated {len(rows)} tenders ({updated_matches} high-confidence matches)!")
                st.rerun()
            except Exception as e:
                st.error(f"Re-evaluation error: {e}")
    with re_col2:
        st.caption("Tip: After adding new keywords above, click **Re-evaluate Existing Tenders** to retroactively match already-scraped records in `consint_tenders.db`.")

    st.markdown("---")
    st.markdown("### 📚 Updated Keyword Knowledge Base")

    kb_tab1, kb_tab2, kb_tab3, kb_tab4, kb_tab5, kb_tab6 = st.tabs([
        "🎯 Layer 3: Scope & Product Keywords",
        "🏛️ Layer 1: Authorities (28 States + 8 UTs)",
        "📄 Layer 2: Tender Signals",
        "🗂️ Business Categories (27)",
        "🔎 Boolean Search Master",
        "📥 8-Sheet Excel Master"
    ])

    with kb_tab1:
        all_kws = kb.get_keywords()
        fk1, fk2, fk3, fk4 = st.columns([2.2, 1.4, 1.3, 1.1])
        with fk1:
            kw_search = st.text_input("Search keywords", "", placeholder="Filter by keyword, category, use case, or context...", label_visibility="collapsed", key="kb_kw_search")
        with fk2:
            kw_cat_opts = ["All Categories"] + sorted(list(set(k["category"] for k in all_kws)))
            kw_cat_sel = st.selectbox("Category", kw_cat_opts, label_visibility="collapsed", key="kb_kw_cat")
        with fk3:
            kw_prod_opts = ["All Products"] + sorted(list(set(k["product"] for k in all_kws)))
            kw_prod_sel = st.selectbox("Product", kw_prod_opts, label_visibility="collapsed", key="kb_kw_prod")
        with fk4:
            kw_src_sel = st.selectbox("Source", ["All Sources", "Custom Only", "Built-in Only"], label_visibility="collapsed", key="kb_kw_src")

        filtered_kws = all_kws
        if kw_search:
            qs = kw_search.lower()
            filtered_kws = [
                k for k in filtered_kws
                if qs in k["keyword"].lower()
                or qs in k["category"].lower()
                or qs in k["product"].lower()
                or qs in str(k.get("use_case", "")).lower()
            ]
        if kw_cat_sel != "All Categories":
            filtered_kws = [k for k in filtered_kws if k["category"] == kw_cat_sel]
        if kw_prod_sel != "All Products":
            filtered_kws = [k for k in filtered_kws if k["product"] == kw_prod_sel]
        if kw_src_sel == "Custom Only":
            filtered_kws = [k for k in filtered_kws if k["source"] == "Custom"]
        elif kw_src_sel == "Built-in Only":
            filtered_kws = [k for k in filtered_kws if k["source"] == "Built-in"]

        st.caption(f"Showing **{len(filtered_kws)}** of **{len(all_kws)}** active scope keywords (live from Knowledge Base).")
        df_kb_kws = pd.DataFrame([
            {
                "ID": k["id"],
                "Keyword": k["keyword"],
                "Category": k["category"],
                "Target Product": k["product"],
                "Use Case": k["use_case"],
                "Priority": f"Tier {k['tier']}",
                "Match Mode": k["match_type"].title(),
                "Require Context": k["require_any"] or "-",
                "Source": k["source"],
            }
            for k in filtered_kws
        ])
        st.dataframe(df_kb_kws, use_container_width=True, hide_index=True)

        custom_kws = [k for k in all_kws if k["source"] == "Custom"]
        if custom_kws:
            with st.expander(f"Manage Custom Keywords ({len(custom_kws)})", expanded=False):
                del_opts = {f"#{k['id']} — {k['keyword']} ({k['product']})": k["id"] for k in custom_kws}
                sel_del = st.selectbox("Select custom keyword to remove", list(del_opts.keys()))
                if st.button("🗑️ Remove Selected Custom Keyword"):
                    if kb.delete_keyword(del_opts[sel_del]):
                        matcher.load_rules()
                        st.session_state["kb_flash"] = "Custom keyword removed."
                        st.rerun()

    with kb_tab2:
        all_auths = kb.get_authorities()
        fa1, fa2 = st.columns([2.2, 1.5])
        with fa1:
            auth_search = st.text_input("Search authorities", "", placeholder="Search state, UT, ministry, NHM, AIIMS, medical corporation...", label_visibility="collapsed", key="kb_auth_search")
        with fa2:
            auth_grp_opts = ["All Authority Groups"] + sorted(list(set(a["authority_group"] for a in all_auths)))
            auth_grp_sel = st.selectbox("Authority Group", auth_grp_opts, label_visibility="collapsed", key="kb_auth_grp")

        filtered_auths = all_auths
        if auth_search:
            aq = auth_search.lower()
            filtered_auths = [
                a for a in filtered_auths
                if aq in a["state_or_ut"].lower()
                or aq in a["entity_name"].lower()
                or aq in a["aliases"].lower()
                or aq in a["authority_group"].lower()
            ]
        if auth_grp_sel != "All Authority Groups":
            filtered_auths = [a for a in filtered_auths if a["authority_group"] == auth_grp_sel]

        st.caption(f"Showing **{len(filtered_auths)}** authority entries covering Central Ministries, Schemes, Institutes, and **28 States + 8 UTs**.")
        st.dataframe(
            pd.DataFrame([
                {
                    "Authority Group": a["authority_group"],
                    "State / UT / Scope": a["state_or_ut"],
                    "Entity Name": a["entity_name"],
                    "Discovery Keywords & Aliases": a["aliases"],
                    "Source": a["source"],
                }
                for a in filtered_auths
            ]),
            use_container_width=True,
            hide_index=True
        )

    with kb_tab3:
        all_tt = kb.get_tender_types()
        st.caption(f"**{len(all_tt)}** Layer-2 Tender Discovery & Lifecycle signals (used to identify RFPs, EOIs, GeM Bids, Empanelments, Corrigenda, and Retenders without polluting high-precision product scores).")
        st.dataframe(
            pd.DataFrame([
                {
                    "#": idx + 1,
                    "Tender Signal Keyword": t["keyword"],
                    "Signal Category": t["sub_category"],
                    "Source": t["source"],
                }
                for idx, t in enumerate(all_tt)
            ]),
            use_container_width=True,
            hide_index=True
        )

    with kb_tab4:
        all_cats = kb.get_category_mappings()
        st.caption(f"Recommended mapping across **{len(all_cats)}** Pre-Sales & GTM business verticals.")
        st.dataframe(
            pd.DataFrame([
                {
                    "#": idx + 1,
                    "Business Category": m["business_category"],
                    "Primary Scraping Keywords": m["primary_keywords"],
                }
                for idx, m in enumerate(all_cats)
            ]),
            use_container_width=True,
            hide_index=True
        )

    with kb_tab5:
        all_bools = kb.get_boolean_queries()
        st.caption("Copy-ready Boolean search combinations for portal searches, automated crawlers, and GeM/CPPP queries.")
        for b in all_bools:
            st.markdown(f"**{b['name']}** (`{b['category']}`)")
            if b.get("notes"):
                st.caption(b["notes"])
            st.code(b["query_text"], language="text")

    with kb_tab6:
        st.markdown(
            "Generate the **8-sheet PAN-India Tender Keyword & Tracking Master** (`ConsInt_PAN_India_Tender_Keyword_Master.xlsx`) "
            "combining Authority Master, State Keyword Master, Tender Keywords, Boolean Search Master, Portal Master, "
            "Scraped Opportunities, Qualified Opportunities, and Bid / No-Bid Tracker."
        )
        from core.keyword_kb import MASTER_WORKBOOK_PATH
        wb_target = Path(st.session_state.get("master_wb_path") or MASTER_WORKBOOK_PATH)
        if st.button("🛠️ Build Latest 8-Sheet Excel Master", type="primary"):
            try:
                wb_target = kb.export_master_workbook()
                st.session_state["master_wb_path"] = str(wb_target)
                st.success(f"Generated latest 8-sheet Excel Master at `{wb_target.name}`!")
            except Exception as e:
                st.error(f"Could not generate Excel workbook: {e}")
        if not wb_target.exists():
            try:
                wb_target = kb.export_master_workbook()
                st.session_state["master_wb_path"] = str(wb_target)
            except Exception:
                pass
        if wb_target.exists():
            with open(wb_target, "rb") as xf:
                st.download_button(
                    "📥 Download 8-Sheet Excel Master (.xlsx)",
                    data=xf.read(),
                    file_name=wb_target.name,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
