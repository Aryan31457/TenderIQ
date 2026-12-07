import re
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pandas as pd

try:
    from rapidfuzz import fuzz
    RAPIDFUZZ_AVAILABLE = True
except ImportError:
    import difflib
    RAPIDFUZZ_AVAILABLE = False

from config import (
    KEYWORDS_CSV_PATH,
    MATCH_MODE,
    FUZZY_THRESHOLD,
    CASE_SENSITIVE_ACRONYMS,
    ACRONYM_SIMILARITY_THRESHOLD
)

class ConsIntKeywordMatcher:
    """
    Intelligent Fuzzy & Similarity Search Matching Engine for ConsInt Tenders.
    Supports:
      - Similarity-based fuzzy matching for multi-word phrases (token reordering, typos, inflectional variants)
      - Case-sensitive similarity matching for acronyms (HMIS, EMR, LIMS, ABDM, etc.) to prevent false positives
      - Contextual co-occurrence enforcement (require_any)
      - Fully environment-configurable thresholds and modes via config.py / .env
    """
    def __init__(
        self,
        csv_path: Optional[str] = None,
        fuzzy_threshold: Optional[float] = None,
        match_mode: Optional[str] = None,
        case_sensitive_acronyms: Optional[bool] = None
    ):
        self.csv_path = Path(csv_path or KEYWORDS_CSV_PATH)
        self.fuzzy_threshold = fuzzy_threshold if fuzzy_threshold is not None else FUZZY_THRESHOLD
        self.match_mode = match_mode or MATCH_MODE
        self.case_sensitive_acronyms = (
            case_sensitive_acronyms if case_sensitive_acronyms is not None else CASE_SENSITIVE_ACRONYMS
        )
        self.acronym_threshold = ACRONYM_SIMILARITY_THRESHOLD

        self.rules: List[Dict[str, Any]] = []
        self._tier_weights = {1: 10, 2: 5, 3: 2}
        self._authority_terms: List[str] = []
        self._tender_signal_terms: List[str] = []
        self.load_rules()

    def _compile_rule(
        self,
        kw: str,
        product: str,
        use_case: str,
        tier: int,
        match_type: str,
        require_any_str: str,
    ) -> Dict[str, Any]:
        if match_type == "acronym":
            exact_regex = re.compile(rf"\b{re.escape(kw)}\b", 0 if self.case_sensitive_acronyms else re.IGNORECASE)
        else:
            escaped = re.escape(kw).replace(r"\ ", r"\s+")
            exact_regex = re.compile(rf"\b{escaped}\b", re.IGNORECASE)

        require_terms = []
        require_regex = None
        if require_any_str and require_any_str != "nan":
            require_terms = [t.strip() for t in require_any_str.split("|") if t.strip()]
            if require_terms:
                pattern_str = r"\b(" + "|".join(re.escape(t) for t in require_terms) + r")\b"
                require_regex = re.compile(pattern_str, re.IGNORECASE)

        return {
            "keyword": kw,
            "keyword_clean": kw.lower(),
            "keyword_len": len(kw.split()),
            "product": product,
            "use_case": use_case,
            "tier": tier,
            "match_type": match_type,
            "exact_regex": exact_regex,
            "require_terms": require_terms,
            "require_regex": require_regex,
            "require_raw": require_any_str,
        }

    def load_rules(self):
        """Loads and prepares keyword rules from Master CSV and Knowledge Base DB."""
        if not self.csv_path.exists():
            raise FileNotFoundError(f"Keywords CSV file not found at: {self.csv_path}")

        df = pd.read_csv(self.csv_path)
        self.rules.clear()
        seen_kw = set()

        for _, row in df.iterrows():
            kw = str(row["keyword"]).strip()
            if not kw or pd.isna(row["keyword"]) or kw.lower() in seen_kw:
                continue
            seen_kw.add(kw.lower())

            product = str(row.get("product", "Cross-cutting")).strip()
            use_case = str(row.get("use_case", "ALL")).strip()
            tier = int(row.get("tier", 2))
            match_type = str(row.get("match", "phrase")).strip().lower()
            require_any_str = str(row.get("require_any", "")).strip() if pd.notna(row.get("require_any")) else ""
            self.rules.append(self._compile_rule(kw, product, use_case, tier, match_type, require_any_str))

        # Merge any custom KB keywords & Layer 1/2 discovery terms from SQLite
        try:
            from core.keyword_kb import KeywordKnowledgeBase
            kb = KeywordKnowledgeBase(csv_path=self.csv_path)
            for row in kb.get_keywords():
                kw = str(row["keyword"]).strip()
                if not kw or kw.lower() in seen_kw:
                    continue
                seen_kw.add(kw.lower())
                self.rules.append(self._compile_rule(
                    kw,
                    str(row.get("product", "Cross-cutting")).strip(),
                    str(row.get("use_case", "ALL")).strip(),
                    int(row.get("tier", 1)),
                    str(row.get("match_type", "phrase")).strip().lower(),
                    str(row.get("require_any", "") or "").strip(),
                ))
            self._authority_terms = kb.get_authority_alias_terms()
            self._tender_signal_terms = [t["keyword"] for t in kb.get_tender_types()]
        except Exception:
            self._authority_terms = []
            self._tender_signal_terms = []

    def _calc_similarity(self, s1: str, s2: str) -> float:
        """Calculates similarity score (0.0 to 100.0) using rapidfuzz or difflib fallback."""
        if RAPIDFUZZ_AVAILABLE:
            return float(fuzz.token_set_ratio(s1, s2))
        else:
            matcher = difflib.SequenceMatcher(None, s1.lower(), s2.lower())
            return float(matcher.ratio() * 100.0)

    def _match_acronym(self, keyword: str, text: str) -> Tuple[bool, float, str]:
        """
        Similarity match for acronyms (e.g. HMIS, EMR, ABDM, LIMS, CPRMS).
        Preserves case-sensitivity to prevent false positive substring collisions.
        """
        # 1. First test direct word-boundary regex match
        flags = 0 if self.case_sensitive_acronyms else re.IGNORECASE
        exact_match = re.search(rf"\b{re.escape(keyword)}\b", text, flags=flags)
        if exact_match:
            return True, 100.0, exact_match.group(0)

        # 2. Extract uppercase or titlecase tokens for fuzzy acronym similarity
        tokens = re.findall(r"\b[A-Za-z0-9\.\-]{2,10}\b", text)
        best_sim = 0.0
        best_token = ""

        clean_kw = keyword.replace(".", "").strip()

        for tok in tokens:
            # If case-sensitive, token must be largely uppercase (e.g. 'HMIS' or 'H.M.I.S.')
            if self.case_sensitive_acronyms:
                letters = [c for c in tok if c.isalpha()]
                if letters and not any(c.isupper() for c in letters):
                    continue

            clean_tok = tok.replace(".", "").strip()

            if RAPIDFUZZ_AVAILABLE:
                sim = float(fuzz.ratio(clean_kw, clean_tok))
            else:
                sim = difflib.SequenceMatcher(None, clean_kw, clean_tok).ratio() * 100.0

            if sim > best_sim:
                best_sim = sim
                best_token = tok

        if best_sim >= self.acronym_threshold:
            return True, round(best_sim, 1), best_token

        return False, 0.0, ""

    def _match_phrase(
        self,
        keyword: str,
        text: str,
        min_coverage: float = 0.8,
        min_sim: Optional[float] = None
    ) -> Tuple[bool, float, str]:
        """
        Similarity match for multi-word phrases.
        Supports configurable token coverage and similarity thresholds for high vs low similarity.
        """
        text_lower = text.lower()
        kw_lower = keyword.lower()
        effective_threshold = self.fuzzy_threshold if min_sim is None else min_sim

        # Special compound terms requiring exact boundary patterns
        if kw_lower in ["ehospital", "e-hospital"]:
            if re.search(r"\be[- ]?hospital\b", text_lower):
                return True, 100.0, "e-Hospital"
            return False, 0.0, ""

        if kw_lower in ["e-pharmacy", "epharmacy"]:
            if re.search(r"\be[- ]?pharmacy\b", text_lower):
                return True, 100.0, "e-Pharmacy"
            return False, 0.0, ""

        if kw_lower in ["de-empanelment", "deempanelment"]:
            if re.search(r"\bde[- ]?empanel\w*\b", text_lower):
                return True, 100.0, "de-empanelment"
            return False, 0.0, ""

        if kw_lower in ["e-sushrut", "esushrut"]:
            if re.search(r"\be[- ]?sushrut\b", text_lower):
                return True, 100.0, "e-Sushrut"
            return False, 0.0, ""

        # 1. Exact regex match (instant 100% score)
        escaped_kw = re.escape(kw_lower).replace(r"\ ", r"\s+")
        exact_match = re.search(rf"\b{escaped_kw}\b", text_lower)
        if exact_match:
            return True, 100.0, exact_match.group(0)

        # 2. Token coverage check: Significant keyword tokens (len >= 2)
        stop_words = {"of", "and", "the", "for", "in", "at", "on", "to", "by", "with", "a", "an"}
        kw_tokens = [w for w in re.split(r"[\s\-_/]+", kw_lower) if len(w) >= 2 and w not in stop_words]
        if not kw_tokens:
            kw_tokens = kw_lower.split()

        text_words = re.findall(r"\b\w+\b", text_lower)
        if not text_words:
            return False, 0.0, ""

        matched_tokens = 0
        for kt in kw_tokens:
            if any(tw == kt or (RAPIDFUZZ_AVAILABLE and fuzz.ratio(kt, tw) >= 85.0) for tw in text_words):
                matched_tokens += 1

        token_coverage = matched_tokens / len(kw_tokens)
        if token_coverage < min_coverage:
            return False, 0.0, ""

        # 3. Sliding window fuzzy score
        kw_len = len(kw_tokens)
        best_sim = 0.0
        best_window = ""
        window_sizes = [kw_len, kw_len + 1, kw_len + 2]

        for wsize in window_sizes:
            for i in range(len(text_words) - wsize + 1):
                window = " ".join(text_words[i:i+wsize])
                if RAPIDFUZZ_AVAILABLE:
                    sim = float(fuzz.token_set_ratio(kw_lower, window))
                else:
                    sim = float(difflib.SequenceMatcher(None, kw_lower, window).ratio() * 100.0)
                if sim > best_sim:
                    best_sim = sim
                    best_window = window

        if best_sim >= effective_threshold:
            return True, round(best_sim, 1), best_window

        return False, 0.0, ""

    def is_potential_candidate(self, title: str, org: str = "", category: str = "") -> bool:
        """
        Stage 1 Fast In-Browser Table Filter.
        Quickly suppresses obviously irrelevant tenders (e.g. road construction, cement,
        civil works, catering, physical hardware) directly from the listing table
        BEFORE visiting deep detail pages.
        """
        combined = f"{title} {org} {category}".lower()

        # 1. Immediate negative suppression check for common civil/non-IT infrastructure
        negative_patterns = [
            r"\b(paving block|asphalt|drainage|culvert|pipeline|borewell|road repair|building maintenance)\b",
            r"\b(catering|canteen|housekeeping|security guard|stationery|printing of forms)\b",
            r"\b(sand gravel|bitumen|tractor|tipper|sewage cleaning|garbage collection)\b"
        ]
        # Only suppress if NO IT/Health/Digital terms appear
        has_positive_anchor = any(
            re.search(rf"\b{re.escape(k)}\b", combined)
            for k in [
                "hospital", "health", "medical", "claim", "fraud", "software", "portal",
                "digitiz", "hmis", "hims", "emr", "ehr", "abdm", "abha", "fhir", "uhi",
                "ai", "ml", "fwa", "idp", "ocr", "icr", "pacs", "ris", "lims",
                "docinsight", "system integrator", "it solution", "analytics"
            ]
        )

        if not has_positive_anchor:
            for neg in negative_patterns:
                if re.search(neg, combined):
                    return False

        # 2. Check if text matches or exhibits high similarity to any of the 346 keywords
        for r in self.rules:
            if r["match_type"] == "acronym":
                if re.search(rf"\b{re.escape(r['keyword'])}\b", f"{title} {org}"):
                    return True
            else:
                if r["keyword_clean"] in combined:
                    return True
                if RAPIDFUZZ_AVAILABLE and fuzz.partial_ratio(r["keyword_clean"], combined) >= 75.0:
                    return True

        # 3. Check general domain anchors
        domain_anchors = [
            "health", "hospital", "medical", "patient", "clinical", "doctor",
            "claim", "adjudication", "insurance", "tpa", "reimbursement", "ayushman", "pmjay", "pm-jay",
            "fraud", "anomaly", "risk", "investigation", "forensic",
            "software", "portal", "system integrator", "cloud", "digitization", "digitisation",
            "mrd", "hmis", "hims", "emr", "ehr", "lims", "abdm", "abha", "pac", "pacs", "ris", "lis",
            "artificial intelligence", "machine learning", "genai", "llm", "analytics"
        ]
        return any(re.search(rf"\b{re.escape(term)}\b", combined) for term in domain_anchors)

    def evaluate_tender(self, tender: Dict[str, Any], transient_text: str = "") -> Dict[str, Any]:
        """
        Stage 3 In-Depth Evaluation:
        Consolidates text data from every nested browser level (basic details,
        covers, work scope, critical dates, authority, NIT descriptions) plus optional
        transient document text, and performs RapidFuzz similarity matching.
        """
        fields_to_check = {
            "title": str(tender.get("Title", "") or ""),
            "organisation": str(tender.get("Organisation Chain", "") or ""),
            "work_description": str(
                tender.get("work_item_details", {}).get("Work Description", "")
                or tender.get("work_item_details", {}).get("Title", "")
                or ""
            ),
            "product_category": str(tender.get("work_item_details", {}).get("Product Category", "") or ""),
        }

        # Covers information text from in-browser extraction
        covers = tender.get("covers", [])
        if covers:
            fields_to_check["covers"] = " ".join([
                f"{c.get('Cover Type', '')} {c.get('Description', '')}"
                for c in covers if isinstance(c, dict)
            ])

        # NIT Document names and descriptions
        nit_docs = tender.get("nit_documents", [])
        if nit_docs:
            fields_to_check["nit_documents"] = " ".join([
                f"{d.get('Document Name', '')} {d.get('Description', '')}"
                for d in nit_docs if isinstance(d, dict)
            ])

        # Optional transient document text (peeked & deleted from memory)
        if transient_text:
            fields_to_check["transient_document_text"] = transient_text[:10000]

        combined_text = " ".join(fields_to_check.values())
        combined_lower = combined_text.lower()

        # 1. Skip single generic word titles like "[Procurement]", "Tender", "Supply", "Works"
        raw_title = tender.get("Title", "") or ""
        clean_title = re.sub(r"[\[\]\(\)\-_/]", "", raw_title).strip().lower()
        if clean_title in ["procurement", "tender", "bids", "nit", "notice", "supply", "work", "works", "civil work"]:
            return {
                "is_matched": False,
                "relevance_score": 0.0,
                "matches_count": 0,
                "highest_tier": None,
                "products": [],
                "matched_records": [],
                "summary_tags": []
            }

        # 2. Strong physical/civil/logistics negative filter:
        physical_civil_patterns = [
            r"\b(dg set|diesel generator|cummins|transformer|substation|electrical installations|fans|fittings|earthing|lightening conductor)\b",
            r"\b(drainage|drain|canal|borewell|pipeline|asphalt|bitumen|cement|paving|masonry|tiling|road repair|landslide|mitigation works|retaining wall|afforestation)\b",
            r"\b(repair and maintenance|balance work|renovation|whitewash|painting work|civil repair|civil work|construction of)\b",
            r"\b(tentage|stage setup|event infrastructure|catering|canteen|furniture|chairs)\b",
            r"\b(hiring.*vehicle|hiring.*104|janni express|taxi hiring|ambulance hiring)\b",
            r"\b(linen washing|laundry|biomedical waste bags|physical sanitation)\b"
        ]
        has_it_anchor = bool(re.search(
            r"\b(software|portal|system integrator|cloud|ai|artificial intelligence|machine learning|generative ai|agentic ai|analytics|algorithm|digitisation|digitization|hmis|hims|emr|ehr|abdm|abha|fhir|uhi|pacs|ris|lims|fwa|idp|ocr|icr|docinsight|it solution|it service)\b",
            combined_lower
        ))
        if not has_it_anchor:
            for n_pat in physical_civil_patterns:
                if re.search(n_pat, combined_lower):
                    return {
                        "is_matched": False,
                        "relevance_score": 0.0,
                        "matches_count": 0,
                        "highest_tier": None,
                        "products": [],
                        "matched_records": [],
                        "summary_tags": []
                    }

        matched_records = []
        seen_keywords = set()
        total_score = 0

        for r in self.rules:
            kw = r["keyword"]
            if kw in seen_keywords:
                continue

            match_found = False
            best_sim = 0.0
            best_segment = ""
            matched_field_name = ""

            # Check across each field
            for fname, fval in fields_to_check.items():
                if not fval:
                    continue

                if r["match_type"] == "acronym":
                    matched, sim, seg = self._match_acronym(kw, fval)
                else:
                    matched, sim, seg = self._match_phrase(kw, fval)

                if matched:
                    match_found = True
                    if sim > best_sim:
                        best_sim = sim
                        best_segment = seg
                        matched_field_name = fname

            if match_found:
                # Enforce contextual co-occurrence if required
                if r["require_regex"] and not r["require_regex"].search(combined_text):
                    # Also try fuzzy match on require_terms
                    req_matched = False
                    for rt in r["require_terms"]:
                        if self._calc_similarity(rt, combined_text) >= 80.0:
                            req_matched = True
                            break
                    if not req_matched:
                        continue

                seen_keywords.add(kw)
                base_weight = self._tier_weights.get(r["tier"], 2)
                # Weighted score incorporates similarity score
                scaled_weight = round(base_weight * (best_sim / 100.0), 1)
                total_score += scaled_weight

                matched_records.append({
                    "keyword": kw,
                    "product": r["product"],
                    "use_case": r["use_case"],
                    "tier": r["tier"],
                    "match_type": r["match_type"],
                    "matched_field": matched_field_name,
                    "similarity_score": best_sim,
                    "matched_segment": best_segment,
                    "base_weight": base_weight,
                    "contribution": scaled_weight
                })

        products = sorted(list(set(m["product"] for m in matched_records)))
        tiers = [m["tier"] for m in matched_records]
        highest_tier = min(tiers) if tiers else None

        # Low similarity / exploratory matching (50% <= similarity < 82%)
        low_sim_records = []
        is_low_sim = False
        max_low_sim = 0.0

        if not matched_records:
            seen_low_kw = set()
            for r in self.rules:
                kw = r["keyword"]
                if kw in seen_low_kw:
                    continue

                for fname, fval in fields_to_check.items():
                    if not fval:
                        continue
                    if r["match_type"] == "acronym":
                        matched, sim, seg = self._match_acronym(kw, fval)
                        if matched and sim >= 65.0:
                            seen_low_kw.add(kw)
                            max_low_sim = max(max_low_sim, sim)
                            low_sim_records.append({
                                "keyword": kw,
                                "product": r["product"],
                                "tier": r["tier"],
                                "similarity_score": sim,
                                "matched_field": fname,
                                "matched_segment": seg,
                                "match_type": "Acronym (Partial)"
                            })
                            break
                    else:
                        matched, sim, seg = self._match_phrase(kw, fval, min_coverage=0.5, min_sim=50.0)
                        if matched:
                            seen_low_kw.add(kw)
                            max_low_sim = max(max_low_sim, sim)
                            low_sim_records.append({
                                "keyword": kw,
                                "product": r["product"],
                                "tier": r["tier"],
                                "similarity_score": sim,
                                "matched_field": fname,
                                "matched_segment": seg,
                                "match_type": "Phrase (50-80% Sim)"
                            })
                            break

            # Also check broad domain keywords (software, hospital, health center, anpr, database, cloud, empanelment)
            if not low_sim_records:
                broad_domain_terms = [
                    ("software", "Agentic AI / ConsInt", "Software System / Platform"),
                    ("application", "Agentic AI / ConsInt", "Application System"),
                    ("database", "Agentic AI / ConsInt", "Database Management"),
                    ("cloud", "Agentic AI / ConsInt", "Cloud Infrastructure"),
                    ("anpr", "Agentic AI / ConsInt", "ANPR / AI Vision"),
                    ("ai", "Agentic AI / ConsInt", "Artificial Intelligence / ML"),
                    ("hospital", "CIPHR", "Hospital Healthcare System"),
                    ("health center", "CIPHR", "Healthcare Facility"),
                    ("medical", "CIPHR", "Medical / Clinical Services"),
                    ("digitization", "CIPHR", "Digitization / Records"),
                    ("digitisation", "CIPHR", "Digitisation / Records"),
                    ("empanelment", "ConsintIQ", "Provider Empanelment / TPA"),
                    ("telemedicine", "CIPHR", "Telemedicine Consultation"),
                    ("claims", "ConsintIQ", "Claims Processing"),
                ]
                for term, prod, desc in broad_domain_terms:
                    m = re.search(rf"\b{re.escape(term)}\b", combined_lower)
                    if m:
                        sim = 60.0 if len(term) <= 3 else 70.0
                        max_low_sim = max(max_low_sim, sim)
                        low_sim_records.append({
                            "keyword": term.upper(),
                            "product": prod,
                            "tier": 2,
                            "similarity_score": sim,
                            "matched_field": "title",
                            "matched_segment": m.group(0),
                            "match_type": f"Domain Anchor ({desc})"
                        })
                        break

            is_low_sim = len(low_sim_records) > 0

        # Layer 1 (Authority Discovery) & Layer 2 (Tender Discovery / Lifecycle Signals)
        layer1_authorities = [
            term for term in self._authority_terms
            if len(term) >= 3 and re.search(rf"\b{re.escape(term)}\b", combined_text, re.IGNORECASE)
        ][:10]
        layer2_signals = [
            sig for sig in self._tender_signal_terms
            if re.search(rf"\b{re.escape(sig)}\b", combined_text, re.IGNORECASE)
        ][:10]

        return {
            "is_matched": len(matched_records) > 0,
            "relevance_score": round(total_score, 1),
            "matches_count": len(matched_records),
            "highest_tier": highest_tier,
            "products": products,
            "matched_records": matched_records,
            "summary_tags": [
                f"{m['keyword']} ({m['similarity_score']}% T{m['tier']})"
                for m in matched_records[:5]
            ],
            "is_low_similarity": is_low_sim,
            "low_similarity_score": round(max_low_sim, 1),
            "low_similarity_records": low_sim_records,
            "low_similarity_tags": [
                f"{m['keyword']} ({m['similarity_score']}%)"
                for m in low_sim_records[:5]
            ],
            "layer1_authorities": layer1_authorities,
            "layer2_tender_signals": layer2_signals,
        }

if __name__ == "__main__":
    matcher = ConsIntKeywordMatcher()
    print(f"Matcher initialized in '{matcher.match_mode}' mode. Threshold: {matcher.fuzzy_threshold}%. Case-sensitive acronyms: {matcher.case_sensitive_acronyms}")

    # Test fuzzy phrase variations: 'digitizing medical record' (typo/variant of 'digitization of medical records')
    t_test = {
        "Title": "Tender for digitizing of hospital medical records and cloud PACS solution",
        "Organisation Chain": "State Health Society",
        "work_item_details": {"Work Description": "Vendor must provide complete solution for MRD records digitising, EMR indexing, and ABDM compliance."}
    }
    res = matcher.evaluate_tender(t_test)
    print(f"\nFuzzy Test Matched: {res['is_matched']} | Score: {res['relevance_score']}")
    for m in res["matched_records"]:
        print(f" • [{m['product']} - T{m['tier']}] '{m['keyword']}' -> Sim: {m['similarity_score']}% (Matched: '{m['matched_segment']}')")
