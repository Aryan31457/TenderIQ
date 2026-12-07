import re
from rapidfuzz import fuzz

def check_phrase_advanced(keyword: str, text: str, threshold: float = 85.0):
    text_lower = text.lower()
    kw_lower = keyword.lower()
    
    # Special handling for e-Hospital / eHospital
    if kw_lower in ['ehospital', 'e-hospital']:
        if re.search(r'\be[- ]?hospital\b', text_lower):
            return True, 100.0, 'e-Hospital'
        return False, 0.0, ''

    # Special handling for de-empanelment
    if kw_lower in ['de-empanelment', 'deempanelment']:
        if re.search(r'\bde[- ]?empanel\w*\b', text_lower):
            return True, 100.0, 'de-empanelment'
        return False, 0.0, ''

    # 1. Exact regex match
    escaped = re.escape(kw_lower).replace(r'\ ', r'\s+')
    if re.search(rf'\b{escaped}\b', text_lower):
        return True, 100.0, keyword

    # 2. Token coverage check: Every significant keyword token (len >= 2) must be present or fuzzy matched
    stop_words = {'of', 'and', 'the', 'for', 'in', 'at', 'on', 'to', 'by', 'with', 'a', 'an'}
    kw_tokens = [w for w in re.split(r'[\s\-_/]+', kw_lower) if len(w) >= 2 and w not in stop_words]
    if not kw_tokens:
        kw_tokens = kw_lower.split()

    text_words = re.findall(r'\b\w+\b', text_lower)
    if not text_words:
        return False, 0.0, ''

    # Check token presence
    matched_tokens = 0
    for kt in kw_tokens:
        if any(tw == kt or fuzz.ratio(kt, tw) >= 88.0 for tw in text_words):
            matched_tokens += 1

    token_coverage = matched_tokens / len(kw_tokens)
    if token_coverage < 0.8:  # At least 80% of significant words must be present
        return False, 0.0, ''

    # 3. Sliding window fuzzy score
    kw_len = len(kw_tokens)
    best_sim = 0.0
    best_window = ''
    window_sizes = [kw_len, kw_len + 1, kw_len + 2]
    
    for wsize in window_sizes:
        for i in range(len(text_words) - wsize + 1):
            window = ' '.join(text_words[i:i+wsize])
            sim = fuzz.token_set_ratio(kw_lower, window)
            if sim > best_sim:
                best_sim = sim
                best_window = window

    if best_sim >= threshold:
        return True, round(best_sim, 1), best_window

    return False, 0.0, ''

test_cases = [
    ('ai platform', 'Providing platform and drain on the westside of Gingee salai near Legislative Assembly'),
    ('de-empanelment', 'Empanelment of agencies for providing Tentage, Events infrastructure and allied services'),
    ('ehospital', 'Troubleshooting and Rectification of 380 kVA Cummins DG Set Installed at Main Hospital BHEL'),
    ('ehospital', 'SITC of Transformer Work At MG Hospital Bhilwara'),
    ('ehospital', 'Supplying Installation of Electrical Installations at 30 Bedded Civil Hospital at Dalash'),
    ('AI based procurement', 'Procurement'),
    ('medical audit', 'HIRING 104 JANNI EXPRESS'),
    ('e-Hospital', 'Implementation of e-Hospital cloud solution across medical colleges'),
    ('digitisation of medical records', 'Tender for digitisation of hospital medical records and scanning'),
    ('AI based procurement', 'AI based automated procurement and tender analysis system')
]

if __name__ == '__main__':
    for kw, txt in test_cases:
        res, sim, seg = check_phrase_advanced(kw, txt)
        status = 'MATCH' if res else 'REJECT'
        print(f'[{status:6s}] kw=\"{kw}\" | sim={sim:.1f}% | text=\"{txt[:45]}...\"')
