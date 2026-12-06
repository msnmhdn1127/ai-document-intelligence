"""Traditional (no-LLM) baseline: OCR/native text + keyword rules per CUAD category.

It exists to anchor the comparison: what do you get from OCR plus hand-written rules,
at zero model cost? Each category has a few trigger patterns; every sentence that matches
becomes an excerpt (up to three per category).
"""

import re

RULES: dict[str, list[str]] = {
    "Document Name": [r"^\s*[A-Z][A-Z \-&,]{6,}AGREEMENT\b"],
    "Parties": [r"\bby and between\b", r"\bbetween\b.*\band\b.*\(\s*[\"“]"],
    "Agreement Date": [r"\b(dated|made and entered into|entered into)\b.*\b(as of|on)\b"],
    "Effective Date": [r"\beffective date\b", r"\beffective as of\b"],
    "Expiration Date": [r"\b(shall|will) (expire|terminate) on\b", r"\binitial term\b"],
    "Renewal Term": [r"\b(automatically )?renew(ed|al)?\b.*\b(term|period|year)s?\b"],
    "Notice Period To Terminate Renewal": [
        r"\bnotice\b.*\b(non-?renewal|not to renew)\b",
        r"\b\d+ days\b.*\bprior to\b.*\b(end|expiration)\b",
    ],
    "Governing Law": [r"\bgoverned by\b.*\blaws? of\b", r"\bgoverning law\b"],
    "Most Favored Nation": [r"\bmost favou?red\b", r"\bno less favou?rable\b"],
    "Non-Compete": [r"\bnon-?compet", r"\bshall not\b.*\bcompet"],
    "Exclusivity": [
        r"\bexclusive (right|distributor|supplier|provider|basis)\b",
        r"\bexclusively\b",
    ],
    "No-Solicit Of Customers": [r"\bsolicit\b.*\bcustomers?\b"],
    "Competitive Restriction Exception": [r"\bnotwithstanding\b.*\bcompet"],
    "No-Solicit Of Employees": [
        r"\bsolicit\b.*\b(employees?|personnel)\b",
        r"\bhire\b.*\bemployees?\b",
    ],
    "Non-Disparagement": [r"\bdisparag"],
    "Termination For Convenience": [
        r"\bterminate\b.*\b(for convenience|for any reason|without cause)\b"
    ],
    "Rofr/Rofo/Rofn": [r"\bright of first (refusal|offer|negotiation)\b"],
    "Change Of Control": [r"\bchange (of|in) control\b", r"\bmerger\b.*\bacquisition\b"],
    "Anti-Assignment": [
        r"\b(may not|shall not)\b.*\bassign\b",
        r"\bassign\b.*\bwithout\b.*\bconsent\b",
    ],
    "Revenue/Profit Sharing": [
        r"\broyalt(y|ies)\b",
        r"\b(revenue|profit)s? shar",
        r"\b\d+% of\b.*\b(revenue|sales)\b",
    ],
    "Price Restrictions": [r"\bprice\b.*\b(increase|adjust|not exceed)\b"],
    "Minimum Commitment": [r"\bminimum\b.*\b(purchase|order|quantity|commitment)\b"],
    "Volume Restriction": [r"\b(maximum|not exceed)\b.*\b(units|volume|quantity)\b"],
    "Ip Ownership Assignment": [
        r"\bhereby assigns?\b",
        r"\bshall (be|become) the (sole and )?exclusive property\b",
    ],
    "Joint Ip Ownership": [r"\bjointly own"],
    "License Grant": [r"\bhereby grants?\b.*\blicen[cs]e\b"],
    "Non-Transferable License": [r"\bnon-?transferable\b"],
    "Affiliate License-Licensor": [r"\blicensor\b.*\baffiliates?\b.*\blicen[cs]e"],
    "Affiliate License-Licensee": [r"\blicensee\b.*\baffiliates?\b"],
    "Unlimited/All-You-Can-Eat-License": [r"\bunlimited\b.*\b(licen[cs]e|use|copies)\b"],
    "Irrevocable Or Perpetual License": [r"\b(irrevocable|perpetual)\b"],
    "Source Code Escrow": [r"\bescrow\b"],
    "Post-Termination Services": [
        r"\b(after|following|upon) (the )?(termination|expiration)\b.*\b(continue|provide|transition)\b"
    ],
    "Audit Rights": [r"\baudit\b", r"\binspect\b.*\b(books|records)\b"],
    "Uncapped Liability": [
        r"\bshall not apply to\b.*\b(indemnif|breach of confidential|gross negligence)\b"
    ],
    "Cap On Liability": [
        r"\b(liability|damages)\b.*\b(shall not exceed|limited to|in no event)\b",
        r"\bin no event\b.*\bliab",
    ],
    "Liquidated Damages": [r"\bliquidated damages\b"],
    "Warranty Duration": [
        r"\bwarrant(y|s|ies)\b.*\b(\d+|one|two|three|twelve)\s*(\(\d+\)\s*)?(days|months|years?)\b"
    ],
    "Insurance": [r"\binsurance\b"],
    "Covenant Not To Sue": [r"\b(covenant|agree)s? not to (sue|challenge|contest)\b"],
    "Third Party Beneficiary": [r"\bthird[- ]party beneficiar"],
}

_COMPILED = {
    c: [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in ps] for c, ps in RULES.items()
}
_SENTENCE = re.compile(r"(?<=[.;:])\s+(?=[A-Z(\"“])|\n\s*\n")


def sentences(text: str) -> list[str]:
    parts = [re.sub(r"\s+", " ", s).strip() for s in _SENTENCE.split(text)]
    return [p for p in parts if 15 <= len(p) <= 1500]


def extract_rules(text: str, max_per_category: int = 3) -> dict[str, list[str]]:
    sents = sentences(text)
    head = text[:2000]
    out: dict[str, list[str]] = {}
    for category, patterns in _COMPILED.items():
        hits: list[str] = []
        if category == "Document Name":
            m = patterns[0].search(head)
            if m:
                hits.append(m.group(0).strip())
        else:
            for s in sents:
                if any(p.search(s) for p in patterns):
                    hits.append(s)
                    if len(hits) >= max_per_category:
                        break
        if hits:
            out[category] = hits
    return out
