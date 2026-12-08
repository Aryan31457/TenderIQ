import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import DATABASE_PATH, DATABASE_URL, EXCEL_PATH, KEYWORDS_CSV_PATH
from core.db_backend import is_postgres_url, open_db_connection

MASTER_DIR = Path(KEYWORDS_CSV_PATH).resolve().parent
MASTER_WORKBOOK_PATH = MASTER_DIR / "ConsInt_PAN_India_Tender_Keyword_Master.xlsx"


# ==============================================================================
# 1. CENTRAL GOVERNMENT – MINISTRY, AUTHORITY, SCHEMES & HOSPITALS (LAYER 1)
# ==============================================================================
CENTRAL_AUTHORITIES: List[Dict[str, str]] = [
    {
        "authority_group": "Central Ministry / Department",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "Ministry of Health and Family Welfare",
        "aliases": "MoHFW, Ministry of Health and Family Welfare, Department of Health and Family Welfare, Department of Health Research",
    },
    {
        "authority_group": "Central Ministry / Department",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "Ministry of AYUSH",
        "aliases": "Ministry of AYUSH, AYUSH",
    },
    {
        "authority_group": "Central Ministry / Department",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "Ministry of Electronics and Information Technology",
        "aliases": "MeitY, Ministry of Electronics and Information Technology",
    },
    {
        "authority_group": "Central Ministry / Department",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "Ministry of Social Justice and Empowerment",
        "aliases": "MoSJE, Ministry of Social Justice and Empowerment",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "National Health Authority",
        "aliases": "NHA, National Health Authority",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "National Health Mission",
        "aliases": "NHM, National Health Mission, NHSRC, National Health Systems Resource Centre",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "National Medical Commission",
        "aliases": "NMC, National Medical Commission",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "CDSCO",
        "aliases": "CDSCO, Central Drugs Standard Control Organisation",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "ICMR",
        "aliases": "ICMR, Indian Council of Medical Research",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "DGHS",
        "aliases": "DGHS, Directorate General of Health Services",
    },
    {
        "authority_group": "Central Health Authority",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "National Institute of Health and Family Welfare",
        "aliases": "NIHFW, National Institute of Health and Family Welfare",
    },
    {
        "authority_group": "Central Health Schemes",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "Ayushman Bharat / PM-JAY / ABDM",
        "aliases": "PM-JAY, Ayushman Bharat, ABDM, ABHA, PM-ABHIM, Ayushman Arogya Mandir, NHM, RBSK, RKSK",
    },
    {
        "authority_group": "Central Hospitals / Institutions",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "AIIMS / Central Institutes of National Importance",
        "aliases": "AIIMS, JIPMER, PGIMER, SGPGIMS, NIMHANS",
    },
    {
        "authority_group": "Central Hospitals / Institutions",
        "state_or_ut": "Central / PAN-India",
        "entity_name": "ESIC & Central Delhi Hospitals",
        "aliases": "ESIC Hospitals, ESIC, Safdarjung Hospital, RML Hospital, Lady Hardinge Medical College",
    },
]

# ==============================================================================
# 2. STATE HEALTH AUTHORITIES – COMMON CATEGORIES ACROSS 28 STATES + 8 UTs
# ==============================================================================
STATE_COMMON_CATEGORIES: List[Dict[str, str]] = [
    {
        "authority_group": "State Common Category – State Health Department",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Health Department",
        "aliases": "Department of Medical Health, Department of Health and Family Welfare, Medical Education Department, Public Health Department",
    },
    {
        "authority_group": "State Common Category – State Health Mission",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Health Mission",
        "aliases": "State Health Society, National Health Mission [State], NHM [State], State Programme Management Unit, State Health Mission",
    },
    {
        "authority_group": "State Common Category – State Health Agency",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Health Agency",
        "aliases": "State Health Agency, SHA, Ayushman Bharat PM-JAY, State Health Assurance Society, State Nodal Agency",
    },
    {
        "authority_group": "State Common Category – State Medical Corporation",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Medical Corporation",
        "aliases": "State Medical Services Corporation, Medical Services Corporation Limited, State Drug Procurement Corporation, Medical Supplies Corporation",
    },
    {
        "authority_group": "State Common Category – State Digital Health",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Digital Health",
        "aliases": "State Digital Health Mission, ABDM State Mission, State Health Systems Resource Centre, Health Information Management System",
    },
    {
        "authority_group": "State Common Category – State IT / e-Governance",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State IT / e-Governance",
        "aliases": "State IT Department, State e-Governance Mission Team, State Data Centre, State Health IT Society, IT Mission",
    },
    {
        "authority_group": "State Common Category – State Procurement",
        "state_or_ut": "All 28 States + 8 UTs",
        "entity_name": "State Procurement",
        "aliases": "State Tender Portal, e-Procurement, Health Tender, Medical Equipment Tender, Hospital IT Tender",
    },
]

# ==============================================================================
# 3. STATE-WISE AUTHORITY DISCOVERY KEYWORDS (ALL 28 STATES + 8 UTs)
# ==============================================================================
STATE_WISE_AUTHORITIES: List[Dict[str, str]] = [
    {"state_or_ut": "Uttar Pradesh", "aliases": "UP NHM, UP State Health Agency, UP Medical Supplies Corporation, UP Medical Health Department"},
    {"state_or_ut": "Bihar", "aliases": "Bihar SHSB, Bihar Medical Services and Infrastructure Corporation, Bihar Health Department"},
    {"state_or_ut": "Rajasthan", "aliases": "Rajasthan NHM, Rajasthan Medical Services Corporation, Rajasthan State Health Assurance Agency"},
    {"state_or_ut": "Madhya Pradesh", "aliases": "MP NHM, MP Public Health Services Corporation, MP State Health Agency"},
    {"state_or_ut": "Haryana", "aliases": "Haryana NHM, Haryana Medical Services Corporation, Haryana State Health Agency"},
    {"state_or_ut": "Punjab", "aliases": "Punjab NHM, Punjab Health Systems Corporation, Punjab State Health Agency"},
    {"state_or_ut": "Uttarakhand", "aliases": "Uttarakhand NHM, Uttarakhand Medical Services Corporation"},
    {"state_or_ut": "Himachal Pradesh", "aliases": "HP NHM, Himachal Pradesh State Health Society"},
    {"state_or_ut": "Delhi", "aliases": "Delhi Health Department, Delhi State Health Mission, Delhi State Health Agency"},
    {"state_or_ut": "Gujarat", "aliases": "Gujarat NHM, Gujarat Medical Services Corporation, Gujarat State Health Society"},
    {"state_or_ut": "Maharashtra", "aliases": "Maharashtra NHM, Haffkine Bio-Pharmaceutical Corporation, Maharashtra State Health Assurance Society"},
    {"state_or_ut": "Goa", "aliases": "Goa NHM, Goa State Health Society, Directorate of Health Services"},
    {"state_or_ut": "Chhattisgarh", "aliases": "CG NHM, Chhattisgarh Medical Services Corporation"},
    {"state_or_ut": "Jharkhand", "aliases": "Jharkhand NHM, Jharkhand Medical and Health Infrastructure Development Corporation"},
    {"state_or_ut": "Odisha", "aliases": "Odisha NHM, Odisha State Medical Corporation"},
    {"state_or_ut": "West Bengal", "aliases": "West Bengal NHM, West Bengal Medical Services Corporation"},
    {"state_or_ut": "Assam", "aliases": "Assam NHM, Assam Medical Services Corporation"},
    {"state_or_ut": "Arunachal Pradesh", "aliases": "Arunachal NHM, State Health Society Arunachal Pradesh"},
    {"state_or_ut": "Manipur", "aliases": "Manipur NHM, Manipur State Health Society"},
    {"state_or_ut": "Meghalaya", "aliases": "Meghalaya NHM, Meghalaya Health Systems Strengthening Project"},
    {"state_or_ut": "Mizoram", "aliases": "Mizoram NHM, Mizoram State Health Society"},
    {"state_or_ut": "Nagaland", "aliases": "Nagaland NHM, Nagaland State Health Society"},
    {"state_or_ut": "Tripura", "aliases": "Tripura NHM, Tripura Health Protection Society"},
    {"state_or_ut": "Sikkim", "aliases": "Sikkim NHM, Sikkim State Health Society"},
    {"state_or_ut": "Andhra Pradesh", "aliases": "AP NHM, Andhra Pradesh Medical Services and Infrastructure Development Corporation, Dr NTR Vaidya Seva"},
    {"state_or_ut": "Telangana", "aliases": "Telangana NHM, Telangana State Medical Services and Infrastructure Development Corporation, Aarogyasri"},
    {"state_or_ut": "Karnataka", "aliases": "Karnataka NHM, Karnataka Digital Health Society, Karnataka State Medical Supplies Corporation"},
    {"state_or_ut": "Kerala", "aliases": "Kerala NHM, Kerala Medical Services Corporation, Kerala State Health Agency"},
    {"state_or_ut": "Tamil Nadu", "aliases": "TN NHM, Tamil Nadu Medical Services Corporation, Tamil Nadu Health Systems Project"},
    {"state_or_ut": "Jammu & Kashmir", "aliases": "J&K NHM, J&K Medical Supplies Corporation, State Health Agency"},
    {"state_or_ut": "Ladakh", "aliases": "NHM Ladakh, UT Health Department"},
    {"state_or_ut": "Chandigarh", "aliases": "Chandigarh Health Department, State Health Society Chandigarh"},
    {"state_or_ut": "Puducherry", "aliases": "Puducherry NHM, Directorate of Health and Family Welfare Services"},
    {"state_or_ut": "Andaman & Nicobar", "aliases": "Andaman NHM, Directorate of Health Services"},
    {"state_or_ut": "Lakshadweep", "aliases": "Lakshadweep Health Department, NHM Lakshadweep"},
    {"state_or_ut": "Dadra & Nagar Haveli and Daman & Diu", "aliases": "UT Health Department, NHM UT"},
]

# ==============================================================================
# 4A. TENDER DISCOVERY & LIFECYCLE KEYWORDS (LAYER 2)
# ==============================================================================
TENDER_DISCOVERY_KEYWORDS: List[Dict[str, str]] = [
    {"keyword": "RFP", "sub_category": "General Procurement Identification"},
    {"keyword": "Request for Proposal", "sub_category": "General Procurement Identification"},
    {"keyword": "EOI", "sub_category": "General Procurement Identification"},
    {"keyword": "Expression of Interest", "sub_category": "General Procurement Identification"},
    {"keyword": "RFQ", "sub_category": "General Procurement Identification"},
    {"keyword": "Request for Quotation", "sub_category": "General Procurement Identification"},
    {"keyword": "RFI", "sub_category": "General Procurement Identification"},
    {"keyword": "Request for Information", "sub_category": "General Procurement Identification"},
    {"keyword": "GeM Bid", "sub_category": "General Procurement Identification"},
    {"keyword": "e-Tender", "sub_category": "General Procurement Identification"},
    {"keyword": "Open Tender", "sub_category": "General Procurement Identification"},
    {"keyword": "Global Tender", "sub_category": "General Procurement Identification"},
    {"keyword": "Limited Tender", "sub_category": "General Procurement Identification"},
    {"keyword": "Empanelment", "sub_category": "General Procurement Identification"},
    {"keyword": "Selection of Agency", "sub_category": "General Procurement Identification"},
    {"keyword": "Selection of System Integrator", "sub_category": "General Procurement Identification"},
    {"keyword": "Selection of Implementation Partner", "sub_category": "General Procurement Identification"},
    {"keyword": "Technical Consultant", "sub_category": "General Procurement Identification"},
    {"keyword": "Managed Service Provider", "sub_category": "General Procurement Identification"},
    {"keyword": "Rate Contract", "sub_category": "General Procurement Identification"},
    {"keyword": "Corrigendum", "sub_category": "Lifecycle / Amendment Detection"},
    {"keyword": "Retender", "sub_category": "Lifecycle / Amendment Detection"},
    {"keyword": "Date Extension", "sub_category": "Lifecycle / Amendment Detection"},
    {"keyword": "Cancelled Bid", "sub_category": "Lifecycle / Amendment Detection"},
]

# ==============================================================================
# 4B-4E & 5. CORE SCOPE & PRODUCT KEYWORDS (LAYER 3)
# ==============================================================================
# Format: (keyword, category, product, use_case, tier, match_type, require_any)
PAN_INDIA_SCOPE_KEYWORDS: List[Dict[str, Any]] = [
    # 4B. Healthcare IT and Digital Health
    {"keyword": "Hospital Information Management System", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Hospital Management Information System", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1|C3", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "HMIS", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "acronym", "require_any": ""},
    {"keyword": "HIMS", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "acronym", "require_any": ""},
    {"keyword": "HIS", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": "hospital|health|software|system|platform|clinical|medical|abdm"},
    {"keyword": "Electronic Medical Records", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Electronic Health Records", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "EMR", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": ""},
    {"keyword": "EHR", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": ""},
    {"keyword": "ABDM Integration", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C7", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "ABHA Integration", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C10", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Health Information Exchange", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C7", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Health Data Management", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C6", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Digital Health Platform", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C7", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Healthcare Analytics", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C6", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Health Dashboard", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C6", "tier": 2, "match": "phrase", "require_any": ""},
    {"keyword": "Health Data Repository", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2|C6", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Interoperability", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C7", "tier": 2, "match": "phrase", "require_any": "health|hospital|abdm|fhir|medical|hl7|data|system|platform"},
    {"keyword": "FHIR Integration", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C7", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "UHI Integration", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C7", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Telemedicine Platform", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "e-Hospital", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Hospital Digitization", "category": "Healthcare IT & Digital Health", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},

    # 4C. AI, ML and Automation
    {"keyword": "Artificial Intelligence Healthcare", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "AI Based Healthcare Solution", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Machine Learning Healthcare", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Generative AI Healthcare", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Agentic AI", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "AI Based Decision Support System", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Intelligent Document Processing", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "OCR", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 2, "match": "acronym", "require_any": "document|digitization|digitisation|medical|claim|records|scan|ai|software|platform"},
    {"keyword": "ICR", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 2, "match": "acronym", "require_any": "document|digitization|digitisation|medical|claim|records|scan|ai|software|platform"},
    {"keyword": "Document Digitization", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Claims Automation", "category": "AI, ML & Automation", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Automated Claims Processing", "category": "AI, ML & Automation", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "AI Based Claims Assessment", "category": "AI, ML & Automation", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Fraud Detection", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Fraud Waste and Abuse", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "FWA Analytics", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Predictive Analytics", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 2, "match": "phrase", "require_any": "health|hospital|claim|fraud|risk|medical|insurance|data|platform"},
    {"keyword": "Anomaly Detection", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Risk Analytics", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Medical Data Analytics", "category": "AI, ML & Automation", "product": "CIPHR", "use_case": "C6", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "AI Based Audit", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1|Q2", "tier": 1, "match": "phrase", "require_any": ""},

    # 4D. Insurance, Claims and Fraud Analytics
    {"keyword": "Health Insurance Claims Management", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Claims Processing System", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Claims Management Software", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Fraud Detection System", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Fraud Waste Abuse Monitoring", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Medical Claims Audit", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Pre Authorization Automation", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "TPA Integration", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q3", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Insurance Analytics", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Claims Intelligence", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Provider Fraud Detection", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Beneficiary Fraud Detection", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Duplicate Claims Detection", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Medical Necessity Assessment", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Hospital Empanelment", "category": "Insurance, Claims & Fraud Analytics", "product": "CIPHR", "use_case": "C3", "tier": 1, "match": "phrase", "require_any": "software|system|portal|platform|application|IT|digital|online|automation|AI"},
    {"keyword": "Utilization Review", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q2", "tier": 2, "match": "phrase", "require_any": "claim|medical|health|hospital|insurance|audit"},

    # 4E. Healthcare Infrastructure and Systems
    {"keyword": "Laboratory Information Management System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "LIMS", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": ""},
    {"keyword": "Radiology Information System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "RIS", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": "radiology|pacs|imaging|hospital|health|dicom|system|software"},
    {"keyword": "Picture Archiving Communication System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "PACS", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "acronym", "require_any": ""},
    {"keyword": "Pharmacy Management System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Drug Inventory Management", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Supply Chain Management Healthcare", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Medical Equipment Management", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 2, "match": "phrase", "require_any": "software|system|portal|platform|it|digital|tracking|inventory"},
    {"keyword": "Blood Bank Management System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Diagnostic Information System", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Hospital ERP", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Health MIS", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C6", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Integrated Health Platform", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C2|C7", "tier": 1, "match": "phrase", "require_any": ""},

    # 5. Additional Cross-Vertical Enterprise / Insurer / Banking Scope Keywords
    {"keyword": "Life Insurance Software", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Policy Administration", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 2, "match": "phrase", "require_any": "software|system|platform|insurance|digital|automation"},
    {"keyword": "Underwriting Automation", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintIQ", "use_case": "Q1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Reinsurance Analytics", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R2", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Risk Modelling", "category": "Insurance, Claims & Fraud Analytics", "product": "ConsintRisk", "use_case": "R2", "tier": 2, "match": "phrase", "require_any": "insurance|reinsurance|fraud|credit|financial|analytics|ai"},
    {"keyword": "Pharmacy ERP", "category": "Healthcare Infrastructure & Systems", "product": "CIPHR", "use_case": "C1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Transaction Monitoring", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "AML", "category": "AI, ML & Automation", "product": "ConsintRisk", "use_case": "R1", "tier": 2, "match": "acronym", "require_any": "bank|transaction|monitoring|fraud|compliance|software|system|ai"},
    {"keyword": "Agentic Transaction Management", "category": "AI, ML & Automation", "product": "Cross-cutting", "use_case": "AI", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "Intelligent Workflow Automation", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 1, "match": "phrase", "require_any": ""},
    {"keyword": "IDP", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 2, "match": "acronym", "require_any": "document|ocr|ai|workflow|automation|digitization|extraction"},
    {"keyword": "DocInsight", "category": "AI, ML & Automation", "product": "DocInsight", "use_case": "IDP", "tier": 1, "match": "phrase", "require_any": ""},
]

# ==============================================================================
# 5. BUSINESS CATEGORY MAPPINGS (28 CATEGORIES)
# ==============================================================================
BUSINESS_CATEGORY_MAPPINGS: List[Dict[str, str]] = [
    {"business_category": "Central ministry / department", "primary_keywords": "MoHFW, Department of Health, Health Research, Medical Education"},
    {"business_category": "Central authority / regulator", "primary_keywords": "NHA, NMC, CDSCO, ICMR, DGHS, ABDM"},
    {"business_category": "Central PSU: insurance", "primary_keywords": "LIC, GIC Re, New India Assurance, United India, National Insurance, Oriental Insurance"},
    {"business_category": "Central PSU: banks / other", "primary_keywords": "SBI, PNB, Bank of Baroda, PSU procurement, IT procurement"},
    {"business_category": "Central hospital / institution", "primary_keywords": "AIIMS, JIPMER, PGIMER, ESIC, NIMHANS"},
    {"business_category": "State health agency (scheme)", "primary_keywords": "SHA, PM-JAY, Ayushman Bharat, State Health Assurance"},
    {"business_category": "State health department", "primary_keywords": "NHM, Health Department, Medical Health, Family Welfare"},
    {"business_category": "State IT / e-governance", "primary_keywords": "State IT Mission, e-Governance, Digital Health, State Data Centre"},
    {"business_category": "State medical services corporation", "primary_keywords": "Medical Services Corporation, Medical Supplies, Drug Procurement"},
    {"business_category": "Life insurer", "primary_keywords": "Life Insurance Software, Policy Administration, Claims Management, Underwriting"},
    {"business_category": "Health insurer (SAHI)", "primary_keywords": "Health Claims, Medical Fraud, TPA Integration, Claims Automation"},
    {"business_category": "General insurer", "primary_keywords": "Motor Claims, Health Claims, Fraud Analytics, Risk Management"},
    {"business_category": "Reinsurer", "primary_keywords": "Reinsurance Analytics, Risk Modelling, Claims Intelligence"},
    {"business_category": "TPA", "primary_keywords": "Claims Processing, Medical Audit, Pre-Authorization, OCR"},
    {"business_category": "Hospital chain", "primary_keywords": "HIS, HMIS, EHR, EMR, RCM, Hospital Analytics"},
    {"business_category": "Diagnostics", "primary_keywords": "LIMS, RIS, PACS, Lab Automation"},
    {"business_category": "HMIS / HealthTech", "primary_keywords": "ABDM, FHIR, EHR, Digital Health, Health Analytics"},
    {"business_category": "Pharmacy", "primary_keywords": "Pharmacy ERP, Drug Inventory, Supply Chain"},
    {"business_category": "Bank", "primary_keywords": "Transaction Monitoring, AML, Fraud Analytics, Agentic AI"},
    {"business_category": "NBFC / lender", "primary_keywords": "Loan Management, Underwriting Automation, Fraud Analytics"},
    {"business_category": "Enterprise", "primary_keywords": "Agentic Transaction Management, IDP, Intelligent Workflow Automation"},
    {"business_category": "Govt: health ministry / agency", "primary_keywords": "NHM, NHA, MoHFW, SHA, State Health Society"},
    {"business_category": "Govt: national / social health insurer", "primary_keywords": "PM-JAY, ESIC, CGHS, ECHS"},
    {"business_category": "Govt: regulator", "primary_keywords": "IRDAI, NMC, CDSCO, ICMR"},
    {"business_category": "Govt: other", "primary_keywords": "GeM, CPPP, State e-Procurement"},
    {"business_category": "NHM (All states India)", "primary_keywords": "NHM, State Health Society, SPMU, DPMU, Health MIS"},
    {"business_category": "UNGM (Global)", "primary_keywords": "UNGM, WHO, UNICEF, UNDP, UNOPS, healthcare procurement"},
]

# ==============================================================================
# 6. ADVANCED BOOLEAN SEARCH STRINGS
# ==============================================================================
BOOLEAN_SEARCH_STRINGS: List[Dict[str, str]] = [
    {
        "name": "Search string 1 – State health IT",
        "category": "State Health IT",
        "query_text": '("NHM" OR "State Health Society" OR "Health Department" OR "State Health Agency") AND ("RFP" OR "EOI" OR "Tender" OR "GeM Bid") AND ("HMIS" OR "HIMS" OR "ABDM" OR "Digital Health" OR "Health IT")',
        "notes": "Captures state-level digital health, HMIS, and ABDM tenders across NHM/SHA/Health Departments.",
    },
    {
        "name": "Search string 2 – Central health authority",
        "category": "Central Health Authority",
        "query_text": '("NHA" OR "MoHFW" OR "ICMR" OR "DGHS" OR "NHSRC" OR "ABDM") AND ("RFP" OR "EOI" OR "Tender" OR "RFQ") AND ("AI" OR "Analytics" OR "Software" OR "Digitization" OR "Integration")',
        "notes": "Targets central ministry and regulator AI, analytics, digitization, and integration RFPs.",
    },
    {
        "name": "Search string 3 – Insurance and FWA",
        "category": "Insurance & FWA",
        "query_text": '("Insurance" OR "PM-JAY" OR "SHA" OR "TPA") AND ("Tender" OR "RFP" OR "EOI") AND ("Fraud Detection" OR "Claims Automation" OR "FWA" OR "Medical Audit" OR "Risk Analytics")',
        "notes": "Targets health insurance, PM-JAY SHA, and TPA claims automation & Fraud/Waste/Abuse analytics bids.",
    },
    {
        "name": "Search string 4 – Global healthcare",
        "category": "Global Healthcare (UNGM)",
        "query_text": '("WHO" OR "UNICEF" OR "UNDP" OR "UNOPS") AND ("RFP" OR "ITB" OR "EOI" OR "RFQ") AND ("Digital Health" OR "Health Information System" OR "Healthcare Analytics" OR "Health Data")',
        "notes": "Targets UN agencies (UNGM) digital health, HMIS, and health data analytics procurement notices.",
    },
]


class KeywordKnowledgeBase:
    """
    Reusable 3-Layer Keyword & Authority Knowledge Base backed by SQLite + Master CSV/Excel.
    Layers:
      - Layer 1: Authority Discovery (Central Ministries, Agencies, Schemes, Hospitals + 28 States & 8 UTs)
      - Layer 2: Tender Identification & Lifecycle Signals (RFP, EOI, RFQ, GeM Bid, Empanelment, Corrigendum, Retender)
      - Layer 3: Scope & Product Mapping (CIPHR, ConsintIQ, ConsintRisk, DocInsight, Cross-cutting)
    """

    def __init__(self, db_path: Optional[Path] = None, csv_path: Optional[Path] = None, database_url: Optional[str] = None):
        if database_url is not None:
            self.database_url = database_url.strip()
        elif db_path is not None:
            self.database_url = ""
        else:
            self.database_url = DATABASE_URL
        self.is_postgres = is_postgres_url(self.database_url)
        self.db_path = Path(db_path or DATABASE_PATH)
        if not self.is_postgres:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.csv_path = Path(csv_path or KEYWORDS_CSV_PATH)
        self.init_schema()
        self.seed_defaults()

    def get_connection(self):
        conn, _ = open_db_connection(db_path=self.db_path, database_url=self.database_url)
        return conn

    def init_schema(self):
        with self.get_connection() as conn:
            c = conn.cursor()
            if conn.is_postgres:
                try:
                    exists = c.execute("SELECT to_regclass('public.kb_boolean_queries') IS NOT NULL").fetchone()[0]
                    if exists:
                        return
                except Exception:
                    pass
            c.execute("""
            CREATE TABLE IF NOT EXISTS kb_keywords (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL,
                keyword_lower TEXT NOT NULL UNIQUE,
                category TEXT DEFAULT 'General / Custom',
                product TEXT DEFAULT 'Cross-cutting',
                use_case TEXT DEFAULT 'ALL',
                tier INTEGER DEFAULT 1,
                match_type TEXT DEFAULT 'phrase',
                require_any TEXT DEFAULT '',
                layer TEXT DEFAULT 'Layer 3: Scope & Product Mapping',
                source TEXT DEFAULT 'Built-in',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            c.execute("""
            CREATE TABLE IF NOT EXISTS kb_authorities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                authority_group TEXT NOT NULL,
                state_or_ut TEXT NOT NULL,
                entity_name TEXT NOT NULL,
                aliases TEXT NOT NULL,
                layer TEXT DEFAULT 'Layer 1: Authority Discovery',
                source TEXT DEFAULT 'Built-in',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(authority_group, state_or_ut, entity_name)
            );
            """)
            c.execute("""
            CREATE TABLE IF NOT EXISTS kb_tender_types (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL UNIQUE,
                sub_category TEXT DEFAULT 'General Procurement Identification',
                layer TEXT DEFAULT 'Layer 2: Tender Discovery',
                source TEXT DEFAULT 'Built-in',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            c.execute("""
            CREATE TABLE IF NOT EXISTS kb_category_mappings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_category TEXT NOT NULL UNIQUE,
                primary_keywords TEXT NOT NULL,
                source TEXT DEFAULT 'Built-in',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            c.execute("""
            CREATE TABLE IF NOT EXISTS kb_boolean_queries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                query_text TEXT NOT NULL,
                notes TEXT DEFAULT '',
                source TEXT DEFAULT 'Built-in',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            conn.commit()

    def _infer_category(self, product: str, keyword: str) -> str:
        kw_l = keyword.lower()
        if any(t in kw_l for t in ["claim", "tpa", "pre-auth", "preauth", "insurance", "fraud", "fwa", "anomaly", "risk", "audit", "underwriting", "reinsurance"]):
            return "Insurance, Claims & Fraud Analytics"
        if any(t in kw_l for t in ["ai", "machine learning", "genai", "llm", "ocr", "icr", "idp", "document", "agentic", "automation", "analytics"]):
            return "AI, ML & Automation"
        if any(t in kw_l for t in ["lims", "pacs", "ris", "pharmacy", "drug inventory", "blood bank", "diagnostic", "equipment", "supply chain", "erp"]):
            return "Healthcare Infrastructure & Systems"
        if product == "ConsintIQ":
            return "Insurance, Claims & Fraud Analytics"
        if product == "ConsintRisk":
            return "AI, ML & Automation"
        if product == "DocInsight":
            return "AI, ML & Automation"
        return "Healthcare IT & Digital Health"

    def _append_to_csv_if_missing(self, rows_to_append: List[Dict[str, Any]]):
        if not rows_to_append or not self.csv_path.exists():
            return
        df = pd.read_csv(self.csv_path)
        existing_lower = set(df["keyword"].dropna().astype(str).str.strip().str.lower())
        new_rows = []
        for item in rows_to_append:
            kw = str(item["keyword"]).strip()
            if not kw or kw.lower() in existing_lower:
                continue
            existing_lower.add(kw.lower())
            new_rows.append({
                "keyword": kw,
                "product": item.get("product", "Cross-cutting"),
                "use_case": item.get("use_case", "ALL"),
                "tier": int(item.get("tier", 1)),
                "match": item.get("match", item.get("match_type", "phrase")),
                "require_any": item.get("require_any", ""),
            })
        if new_rows:
            df_out = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
            df_out.to_csv(self.csv_path, index=False, encoding="utf-8")

    def seed_defaults(self):
        """Idempotently seeds CSV rules + PAN-India keyword/authority knowledge base."""
        # 1. Sync PAN-India Layer 3 scope keywords into Master CSV first
        self._append_to_csv_if_missing(PAN_INDIA_SCOPE_KEYWORDS)

        csv_categories = {
            item["keyword"].strip().lower(): item["category"]
            for item in PAN_INDIA_SCOPE_KEYWORDS
        }

        with self.get_connection() as conn:
            c = conn.cursor()

            # Fast-path skip when KB is already populated (1 round-trip on remote Postgres)
            try:
                chk = c.execute("""
                    SELECT
                        EXISTS(SELECT 1 FROM kb_keywords) AS k1,
                        EXISTS(SELECT 1 FROM kb_authorities) AS k2,
                        EXISTS(SELECT 1 FROM kb_tender_types) AS k3,
                        EXISTS(SELECT 1 FROM kb_category_mappings) AS k4,
                        EXISTS(SELECT 1 FROM kb_boolean_queries) AS k5
                """).fetchone()
                if chk and all(bool(chk[i]) for i in range(5)):
                    return
            except Exception:
                pass

            # 2. Seed kb_keywords from Master CSV
            if self.csv_path.exists():
                df = pd.read_csv(self.csv_path)
                kw_batch = []
                for _, row in df.iterrows():
                    kw = str(row.get("keyword", "")).strip()
                    if not kw or pd.isna(row.get("keyword")):
                        continue
                    kw_l = kw.lower()
                    product = str(row.get("product", "Cross-cutting")).strip()
                    use_case = str(row.get("use_case", "ALL")).strip()
                    tier = int(row.get("tier", 1))
                    match_type = str(row.get("match", "phrase")).strip().lower()
                    require_any = str(row.get("require_any", "")).strip() if pd.notna(row.get("require_any")) else ""
                    if require_any == "nan":
                        require_any = ""
                    category = csv_categories.get(kw_l) or self._infer_category(product, kw)
                    kw_batch.append((kw, kw_l, category, product, use_case, tier, match_type, require_any))

                c.executemany(
                    """
                    INSERT OR IGNORE INTO kb_keywords (
                        keyword, keyword_lower, category, product, use_case, tier, match_type, require_any, layer, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Layer 3: Scope & Product Mapping', 'Built-in')
                    """,
                    kw_batch,
                )

            # 3. Seed kb_authorities (Central + State Common + 28 States & 8 UTs)
            c.executemany(
                """
                INSERT OR IGNORE INTO kb_authorities (
                    authority_group, state_or_ut, entity_name, aliases, layer, source
                ) VALUES (?, ?, ?, ?, 'Layer 1: Authority Discovery', 'Built-in')
                """,
                [
                    (item["authority_group"], item["state_or_ut"], item["entity_name"], item["aliases"])
                    for item in CENTRAL_AUTHORITIES + STATE_COMMON_CATEGORIES
                ],
            )

            c.executemany(
                """
                INSERT OR IGNORE INTO kb_authorities (
                    authority_group, state_or_ut, entity_name, aliases, layer, source
                ) VALUES (?, ?, ?, ?, 'Layer 1: Authority Discovery', 'Built-in')
                """,
                [
                    (
                        "State / UT Authority Discovery",
                        st_item["state_or_ut"],
                        f"{st_item['state_or_ut']} Health Authorities",
                        st_item["aliases"],
                    )
                    for st_item in STATE_WISE_AUTHORITIES
                ],
            )

            # 4. Seed kb_tender_types (Layer 2)
            c.executemany(
                """
                INSERT OR IGNORE INTO kb_tender_types (
                    keyword, sub_category, layer, source
                ) VALUES (?, ?, 'Layer 2: Tender Discovery', 'Built-in')
                """,
                [(t_item["keyword"], t_item["sub_category"]) for t_item in TENDER_DISCOVERY_KEYWORDS],
            )

            # 5. Seed kb_category_mappings (28 business categories)
            c.executemany(
                """
                INSERT OR IGNORE INTO kb_category_mappings (
                    business_category, primary_keywords, source
                ) VALUES (?, ?, 'Built-in')
                """,
                [(m_item["business_category"], m_item["primary_keywords"]) for m_item in BUSINESS_CATEGORY_MAPPINGS],
            )

            # 6. Seed kb_boolean_queries (4 Boolean search strings)
            c.executemany(
                """
                INSERT OR IGNORE INTO kb_boolean_queries (
                    name, category, query_text, notes, source
                ) VALUES (?, ?, ?, ?, 'Built-in')
                """,
                [(b_item["name"], b_item["category"], b_item["query_text"], b_item["notes"]) for b_item in BOOLEAN_SEARCH_STRINGS],
            )

            conn.commit()

    # --------------------------------------------------------------------------
    # CRUD & QUERIES
    # --------------------------------------------------------------------------
    def add_keyword(
        self,
        keyword: str,
        category: str = "Healthcare IT & Digital Health",
        product: str = "CIPHR",
        use_case: str = "CUSTOM",
        tier: int = 1,
        match_type: str = "phrase",
        require_any: str = "",
        source: str = "Custom",
    ) -> Dict[str, Any]:
        kw = keyword.strip()
        if not kw:
            return {"success": False, "message": "Keyword cannot be empty."}
        kw_l = kw.lower()

        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT id FROM kb_keywords WHERE keyword_lower = ?", (kw_l,))
            exists = c.fetchone()
            if exists:
                c.execute("""
                UPDATE kb_keywords
                SET category = ?, product = ?, use_case = ?, tier = ?, match_type = ?, require_any = ?, source = ?
                WHERE id = ?
                """, (category, product, use_case, int(tier), match_type.lower(), require_any.strip(), source, exists["id"]))
                action = "updated"
            else:
                c.execute("""
                INSERT INTO kb_keywords (
                    keyword, keyword_lower, category, product, use_case, tier, match_type, require_any, layer, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Layer 3: Scope & Product Mapping', ?)
                """, (kw, kw_l, category, product, use_case, int(tier), match_type.lower(), require_any.strip(), source))
                action = "added"
            conn.commit()

        # Keep Master CSV synchronized for ConsIntKeywordMatcher & CLI pipelines
        if self.csv_path.exists():
            df = pd.read_csv(self.csv_path)
            mask = df["keyword"].astype(str).str.strip().str.lower() == kw_l
            if mask.any():
                df.loc[mask, ["product", "use_case", "tier", "match", "require_any"]] = [
                    product, use_case, int(tier), match_type.lower(), require_any.strip()
                ]
            else:
                df = pd.concat([df, pd.DataFrame([{
                    "keyword": kw,
                    "product": product,
                    "use_case": use_case,
                    "tier": int(tier),
                    "match": match_type.lower(),
                    "require_any": require_any.strip(),
                }])], ignore_index=True)
            df.to_csv(self.csv_path, index=False, encoding="utf-8")

        return {"success": True, "action": action, "keyword": kw}

    def add_authority(
        self,
        authority_group: str,
        state_or_ut: str,
        entity_name: str,
        aliases: str,
        source: str = "Custom",
    ) -> Dict[str, Any]:
        ent = entity_name.strip()
        als = aliases.strip()
        if not ent or not als:
            return {"success": False, "message": "Entity name and aliases are required."}
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("""
            INSERT INTO kb_authorities (authority_group, state_or_ut, entity_name, aliases, layer, source)
            VALUES (?, ?, ?, ?, 'Layer 1: Authority Discovery', ?)
            ON CONFLICT(authority_group, state_or_ut, entity_name) DO UPDATE SET
                aliases = excluded.aliases,
                source = excluded.source
            """, (authority_group.strip(), state_or_ut.strip(), ent, als, source))
            conn.commit()
        return {"success": True, "entity_name": ent}

    def add_tender_type(self, keyword: str, sub_category: str = "Custom Procurement Signal") -> Dict[str, Any]:
        kw = keyword.strip()
        if not kw:
            return {"success": False, "message": "Term cannot be empty."}
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("""
            INSERT INTO kb_tender_types (keyword, sub_category, layer, source)
            VALUES (?, ?, 'Layer 2: Tender Discovery', 'Custom')
            ON CONFLICT(keyword) DO UPDATE SET sub_category = excluded.sub_category
            """, (kw, sub_category.strip()))
            conn.commit()
        return {"success": True, "keyword": kw}

    def add_boolean_query(self, name: str, category: str, query_text: str, notes: str = "") -> Dict[str, Any]:
        nm = name.strip()
        qt = query_text.strip()
        if not nm or not qt:
            return {"success": False, "message": "Query name and Boolean string are required."}
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("""
            INSERT INTO kb_boolean_queries (name, category, query_text, notes, source)
            VALUES (?, ?, ?, ?, 'Custom')
            ON CONFLICT(name) DO UPDATE SET
                category = excluded.category,
                query_text = excluded.query_text,
                notes = excluded.notes
            """, (nm, category.strip(), qt, notes.strip()))
            conn.commit()
        return {"success": True, "name": nm}

    def delete_keyword(self, keyword_id: int) -> bool:
        with self.get_connection() as conn:
            c = conn.cursor()
            c.execute("SELECT keyword, source FROM kb_keywords WHERE id = ?", (keyword_id,))
            row = c.fetchone()
            if not row:
                return False
            kw_l = row["keyword"].strip().lower()
            c.execute("DELETE FROM kb_keywords WHERE id = ?", (keyword_id,))
            conn.commit()
        if self.csv_path.exists():
            df = pd.read_csv(self.csv_path)
            df = df[df["keyword"].astype(str).str.strip().str.lower() != kw_l]
            df.to_csv(self.csv_path, index=False, encoding="utf-8")
        return True

    def get_keywords(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM kb_keywords ORDER BY source DESC, tier ASC, id DESC").fetchall()]

    def get_authorities(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM kb_authorities ORDER BY source DESC, id ASC").fetchall()]

    def get_tender_types(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM kb_tender_types ORDER BY source DESC, id ASC").fetchall()]

    def get_category_mappings(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM kb_category_mappings ORDER BY id ASC").fetchall()]

    def get_boolean_queries(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM kb_boolean_queries ORDER BY source DESC, id ASC").fetchall()]

    def get_stats(self) -> Dict[str, int]:
        with self.get_connection() as conn:
            c = conn.cursor()
            return {
                "scope_keywords": c.execute("SELECT COUNT(*) FROM kb_keywords").fetchone()[0],
                "custom_keywords": c.execute("SELECT COUNT(*) FROM kb_keywords WHERE source = 'Custom'").fetchone()[0],
                "authorities": c.execute("SELECT COUNT(*) FROM kb_authorities").fetchone()[0],
                "tender_types": c.execute("SELECT COUNT(*) FROM kb_tender_types").fetchone()[0],
                "category_mappings": c.execute("SELECT COUNT(*) FROM kb_category_mappings").fetchone()[0],
                "boolean_queries": c.execute("SELECT COUNT(*) FROM kb_boolean_queries").fetchone()[0],
            }

    def get_authority_alias_terms(self) -> List[str]:
        """Flattens all Layer-1 authority names and aliases into unique search terms."""
        terms: List[str] = []
        seen = set()
        for row in self.get_authorities():
            for raw in [row["entity_name"]] + str(row["aliases"]).split(","):
                t = raw.strip()
                if t and "[State]" not in t and t.lower() not in seen:
                    seen.add(t.lower())
                    terms.append(t)
        return terms

    # --------------------------------------------------------------------------
    # 8-SHEET EXCEL MASTER WORKBOOK EXPORT (SECTION 7)
    # --------------------------------------------------------------------------
    def export_master_workbook(self, output_path: Optional[Path] = None) -> Path:
        target = Path(output_path or MASTER_WORKBOOK_PATH)
        target.parent.mkdir(parents=True, exist_ok=True)

        authorities = self.get_authorities()
        central_and_common = [a for a in authorities if a["authority_group"] != "State / UT Authority Discovery"]
        state_only = [a for a in authorities if a["authority_group"] == "State / UT Authority Discovery"]

        df_sheet1 = pd.DataFrame([
            {
                "Authority Group": a["authority_group"],
                "Scope / Region": a["state_or_ut"],
                "Entity / Authority Name": a["entity_name"],
                "Discovery Keywords & Aliases": a["aliases"],
                "Source": a["source"],
            }
            for a in central_and_common
        ])

        df_sheet2 = pd.DataFrame([
            {
                "State / UT": a["state_or_ut"],
                "Authority Name": a["entity_name"],
                "State Discovery Aliases": a["aliases"],
                "Source": a["source"],
            }
            for a in state_only
        ])

        # Sheet 03: Tender Keywords (Layer 2 + Layer 3 + Business Category Mappings)
        kw_rows = [
            {
                "Layer": "Layer 2: Tender Discovery",
                "Category": t["sub_category"],
                "Keyword": t["keyword"],
                "Product": "All",
                "Tier": 1,
                "Match Type": "phrase",
                "Require Any": "",
                "Source": t["source"],
            }
            for t in self.get_tender_types()
        ]
        for k in self.get_keywords():
            kw_rows.append({
                "Layer": k["layer"],
                "Category": k["category"],
                "Keyword": k["keyword"],
                "Product": k["product"],
                "Tier": k["tier"],
                "Match Type": k["match_type"],
                "Require Any": k["require_any"],
                "Source": k["source"],
            })
        for m in self.get_category_mappings():
            kw_rows.append({
                "Layer": "Business Category Mapping",
                "Category": m["business_category"],
                "Keyword": m["primary_keywords"],
                "Product": "Cross-cutting",
                "Tier": 2,
                "Match Type": "mapping",
                "Require Any": "",
                "Source": m["source"],
            })
        df_sheet3 = pd.DataFrame(kw_rows)

        df_sheet4 = pd.DataFrame([
            {
                "Search String Name": b["name"],
                "Category": b["category"],
                "Boolean Query": b["query_text"],
                "Notes": b["notes"],
                "Source": b["source"],
            }
            for b in self.get_boolean_queries()
        ])

        # Sheet 05: Portal Master from India_Tender_Portals.xlsx
        portal_frames = []
        if Path(EXCEL_PATH).exists():
            try:
                xls = pd.ExcelFile(EXCEL_PATH)
                for sname in xls.sheet_names:
                    sdf = pd.read_excel(xls, sheet_name=sname)
                    sdf["Portal Sheet Group"] = sname
                    portal_frames.append(sdf)
            except Exception:
                pass
        df_sheet5 = pd.concat(portal_frames, ignore_index=True) if portal_frames else pd.DataFrame(
            columns=["Portal Name", "URL", "Portal Sheet Group"]
        )

        # Sheets 06, 07, 08: Live DB Tables
        with self.get_connection() as conn:
            rows6 = [dict(r) for r in conn.execute("""
                SELECT tender_id, ref_no, portal_name, title, organisation_chain,
                       tender_value, published_date, closing_date, opening_date,
                       is_matched, relevance_score, products_json, link, last_seen_at
                FROM tenders ORDER BY id DESC
            """).fetchall()]
            df_sheet6 = pd.DataFrame(rows6) if rows6 else pd.DataFrame(columns=[
                "tender_id", "ref_no", "portal_name", "title", "organisation_chain",
                "tender_value", "published_date", "closing_date", "opening_date",
                "is_matched", "relevance_score", "products_json", "link", "last_seen_at",
            ])

            rows7 = [dict(r) for r in conn.execute("""
                SELECT t.tender_id, t.portal_name, t.title, t.organisation_chain,
                       t.tender_value, t.closing_date, t.relevance_score, t.highest_tier,
                       t.products_json,
                       GROUP_CONCAT(DISTINCT tm.keyword) AS matched_keywords,
                       t.link
                FROM tenders t
                LEFT JOIN tender_matches tm ON t.id = tm.tender_id_ref
                WHERE t.is_matched = 1
                GROUP BY t.id
                ORDER BY t.relevance_score DESC, t.id DESC
            """).fetchall()]
            df_sheet7 = pd.DataFrame(rows7) if rows7 else pd.DataFrame(columns=[
                "tender_id", "portal_name", "title", "organisation_chain",
                "tender_value", "closing_date", "relevance_score", "highest_tier",
                "products_json", "matched_keywords", "link",
            ])

            rows8 = [dict(r) for r in conn.execute("""
                SELECT tender_id, portal_name, title, organisation_chain,
                       tender_value, tender_fee, closing_date, target_stage,
                       target_notes, products_json, relevance_score, link
                FROM tenders
                WHERE is_target = 1
                ORDER BY relevance_score DESC, id DESC
            """).fetchall()]
            df_sheet8 = pd.DataFrame(rows8) if rows8 else pd.DataFrame()
            if df_sheet8.empty:
                df_sheet8 = pd.DataFrame(columns=[
                    "tender_id", "portal_name", "title", "organisation_chain",
                    "tender_value", "tender_fee", "closing_date", "target_stage",
                    "target_notes", "products_json", "relevance_score", "link",
                    "Commercial Evaluation", "Technical / PQ-TQ Status", "Bid / No-Bid Decision"
                ])
            else:
                df_sheet8["Commercial Evaluation"] = ""
                df_sheet8["Technical / PQ-TQ Status"] = ""
                df_sheet8["Bid / No-Bid Decision"] = df_sheet8["target_stage"]

        sheets = [
            ("01 - Authority Master", df_sheet1),
            ("02 - State Keyword Master", df_sheet2),
            ("03 - Tender Keywords", df_sheet3),
            ("04 - Boolean Search Master", df_sheet4),
            ("05 - Portal Master", df_sheet5),
            ("06 - Scraped Opportunities", df_sheet6),
            ("07 - Qualified Opportunities", df_sheet7),
            ("08 - Bid No-Bid Tracker", df_sheet8),
        ]

        try:
            with pd.ExcelWriter(target, engine="openpyxl") as writer:
                for sheet_name, df_data in sheets:
                    df_data.to_excel(writer, sheet_name=sheet_name[:31], index=False)
            return target
        except Exception:
            from config import EXPORTS_DIR
            fallback = Path(EXPORTS_DIR) / target.name
            fallback.parent.mkdir(parents=True, exist_ok=True)
            with pd.ExcelWriter(fallback, engine="openpyxl") as writer:
                for sheet_name, df_data in sheets:
                    df_data.to_excel(writer, sheet_name=sheet_name[:31], index=False)
            return fallback


if __name__ == "__main__":
    kb = KeywordKnowledgeBase()
    print("KeywordKnowledgeBase initialized:", kb.get_stats())
    wb_path = kb.export_master_workbook()
    print("Exported 8-sheet Excel Master to:", wb_path)
