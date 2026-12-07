import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.database import ConsIntDatabase
from core.matcher import ConsIntKeywordMatcher

db = ConsIntDatabase()
matcher = ConsIntKeywordMatcher()

sample_tenders = [
    {
        "source_portal": "CPPP eTenders Central",
        "portal_id": "central_portal_cppp_etenders_central_psus_and_autonomous_bodies",
        "Tender ID": "2026_MoHFW_987654_1",
        "Ref No": "MoHFW/ABDM/HMIS/2026/08",
        "Title": "Selection of System Integrator for Implementation of NextGen e-Hospital, HMIS, and ABDM Integration across Central Government Hospitals",
        "Organisation Chain": "Ministry of Health and Family Welfare||National Health Authority (NHA)",
        "Tender Value (INR)": "48,50,00,000",
        "Published Date": "25-Nov-2026 04:00 PM",
        "Closing Date": "22-Dec-2026 05:00 PM",
        "Opening Date": "24-Dec-2026 11:00 AM",
        "Link": "https://etenders.gov.in/eprocure/app",
        "basic_details": {
            "Tender Type": "Open Tender",
            "Form Of Contract": "Works / Service",
            "Tender Category": "IT Services",
            "Payment Mode": "Online"
        },
        "covers": [
            {"Cover No": "1", "Cover Type": "Fee/Technical", "Document Type": ".pdf", "Description": "Technical Compliance & Certifications"},
            {"Cover No": "2", "Cover Type": "Finance", "Document Type": ".xls", "Description": "BOQ Commercial Bid"}
        ],
        "work_item_details": {
            "Work Description": "Comprehensive design, development, cloud hosting, and rollout of Hospital Information Management System (HMIS) with Electronic Health Record (EHR) and EMR integration complying with ABDM and ABHA standards.",
            "Product Category": "Information Technology / Digital Health",
            "Period Of Work(Days)": "1095",
            "Bid Validity(Days)": "180"
        },
        "nit_documents": [
            {"Document Name": "RFP_HMIS_eHospital_ABDM.pdf", "Description": "Request For Proposal", "Size": "2.4 MB"}
        ],
        "work_item_documents": [
            {"Document Type": "BOQ", "Document Name": "Price_Schedule_BOQ.xls", "Size": "420 KB"}
        ]
    },
    {
        "source_portal": "Maharashtra",
        "portal_id": "state_maharashtra",
        "Tender ID": "2026_PHD_1359999_1",
        "Ref No": "SHA/PMJAY/FRAUD-ANALYTICS/2026",
        "Title": "RFP for AI-based Claims Auto-Adjudication, Anomaly Detection, and Fraud Analytics Engine for Ayushman Bharat PM-JAY",
        "Organisation Chain": "Public Health Department||State Health Agency Maharashtra",
        "Tender Value (INR)": "18,20,00,000",
        "Published Date": "26-Nov-2026 10:00 AM",
        "Closing Date": "18-Dec-2026 05:00 PM",
        "Opening Date": "20-Dec-2026 03:00 PM",
        "Link": "https://mahatenders.gov.in/nicgep/app",
        "basic_details": {
            "Tender Type": "Open Tender",
            "Tender Category": "Services / Software",
            "Payment Mode": "Online"
        },
        "covers": [
            {"Cover No": "1", "Cover Type": "Technical", "Document Type": ".pdf", "Description": "Technical Proposal & Case Studies"},
            {"Cover No": "2", "Cover Type": "Finance", "Document Type": ".xls", "Description": "Financial BOQ"}
        ],
        "work_item_details": {
            "Work Description": "Deploying machine learning models for real-time health claims adjudication, claims processing fraud control, hospital grading, and trigger-based field investigation for PM-JAY scheme.",
            "Product Category": "Artificial Intelligence / Risk Analytics",
            "Period Of Work(Days)": "730",
            "Bid Validity(Days)": "120"
        },
        "nit_documents": [
            {"Document Name": "NIT_Claims_Fraud_Analytics.pdf", "Description": "Tender Notice", "Size": "1.8 MB"}
        ]
    }
]

for t in sample_tenders:
    eval_res = matcher.evaluate_tender(t)
    db.upsert_tender(t, eval_res)
    print(f"Upserted: {t['Title'][:50]} | Score: {eval_res['relevance_score']} | Products: {eval_res['products']}")

stats = db.get_kpi_stats()
print("Updated KPI Stats with sample opportunities:", stats)
