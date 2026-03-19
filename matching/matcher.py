"""
Institution Matching Engine
===========================
Resolves noisy partner school names to canonical institution records.

Usage:
    matcher = InstitutionMatcher(institutions)
    results = matcher.match("St. Mary's H.S.", state="CA", city="Los Angeles")
"""

import re
from dataclasses import dataclass, field
from typing import Optional

# thefuzz provides token-set-ratio which handles word reordering and partial matches
# better than raw Levenshtein for school name matching.
try:
    from thefuzz import fuzz
except ImportError:
    # Fallback: basic ratio using difflib
    from difflib import SequenceMatcher

    class fuzz:  # noqa: N801
        @staticmethod
        def token_set_ratio(a: str, b: str) -> int:
            return int(SequenceMatcher(None, a.lower(), b.lower()).ratio() * 100)

        @staticmethod
        def ratio(a: str, b: str) -> int:
            return int(SequenceMatcher(None, a.lower(), b.lower()).ratio() * 100)


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

ABBREVIATIONS = {
    r"\bst\.?\b": "saint",
    r"\bmt\.?\b": "mount",
    r"\bft\.?\b": "fort",
    r"\bh\.?s\.?\b": "high school",
    r"\bsr\.?\b": "senior",
    r"\bjr\.?\b": "junior",
    r"\belem\.?\b": "elementary",
    r"\bsci\.?\b": "science",
    r"\btech\.?\b": "technology",
    r"\bacad\.?\b": "academy",
    r"\bprep\.?\b": "preparatory",
    r"\bintl\.?\b": "international",
    r"\bvoc\.?\b": "vocational",
    r"\btwp\.?\b": "township",
    r"\bctr\.?\b": "center",
    r"\s*&\s*": " and ",
}


def normalize_name(name: str) -> str:
    """Normalize a school name for matching.

    Lowercases, expands common abbreviations, strips punctuation and extra whitespace.
    """
    result = name.lower().strip()

    # Expand abbreviations (order matters — do H.S. before single-letter patterns)
    for pattern, replacement in ABBREVIATIONS.items():
        result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)

    # Replace remaining punctuation with spaces (preserves word separation)
    result = re.sub(r"[^\w\s]", " ", result)

    # Collapse whitespace
    result = re.sub(r"\s+", " ", result).strip()

    return result


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class Institution:
    """Represents a canonical institution record (simplified for matching)."""

    institution_id: str
    name: str
    state: str
    city: str = ""
    zip_code: str = ""
    nces_id: str = ""
    ceeb_code: str = ""
    normalized_name: str = field(init=False)

    def __post_init__(self):
        self.normalized_name = normalize_name(self.name)


@dataclass
class MatchResult:
    """A candidate match with scoring breakdown."""

    institution: Institution
    confidence: float
    name_score: float
    city_score: float
    state_match: bool
    method: str


# ---------------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------------

# Scoring weights — tunable per deployment
WEIGHTS = {
    "name": 0.50,
    "city": 0.25,
    "state": 0.15,
    "zip": 0.05,
    "code": 0.05,  # CEEB or NCES exact match bonus
}

# Thresholds
AUTO_APPROVE_THRESHOLD = 0.90
REVIEW_THRESHOLD = 0.70


class InstitutionMatcher:
    """Matches noisy school names against a corpus of known institutions."""

    def __init__(self, institutions: list[Institution]):
        self.institutions = institutions
        # Index by state for fast candidate filtering
        self._by_state: dict[str, list[Institution]] = {}
        for inst in institutions:
            self._by_state.setdefault(inst.state.upper(), []).append(inst)

    def match(
        self,
        name: str,
        state: str = "",
        city: str = "",
        zip_code: str = "",
        ceeb_code: str = "",
        nces_id: str = "",
        top_n: int = 5,
    ) -> list[MatchResult]:
        """Find the best matching institutions for a noisy input.

        Returns up to top_n results sorted by confidence descending.
        """
        # Step 0: exact code match (highest confidence)
        if ceeb_code or nces_id:
            for inst in self.institutions:
                if (ceeb_code and inst.ceeb_code == ceeb_code) or (
                    nces_id and inst.nces_id == nces_id
                ):
                    return [
                        MatchResult(
                            institution=inst,
                            confidence=0.99,
                            name_score=1.0,
                            city_score=1.0,
                            state_match=True,
                            method="ceeb" if ceeb_code else "nces",
                        )
                    ]

        normalized = normalize_name(name)
        normalized_city = normalize_name(city) if city else ""

        # Step 1: candidate retrieval — filter by state if available
        if state and state.upper() in self._by_state:
            candidates = self._by_state[state.upper()]
        else:
            candidates = self.institutions

        # Step 2: score each candidate
        results: list[MatchResult] = []
        for inst in candidates:
            name_score = fuzz.token_set_ratio(normalized, inst.normalized_name) / 100.0
            city_score = (
                fuzz.token_set_ratio(normalized_city, normalize_name(inst.city)) / 100.0
                if normalized_city and inst.city
                else 0.0
            )
            state_match = (
                state.upper() == inst.state.upper() if state and inst.state else False
            )
            zip_score = (
                1.0 if zip_code and inst.zip_code and zip_code[:3] == inst.zip_code[:3] else 0.0
            )

            confidence = (
                WEIGHTS["name"] * name_score
                + WEIGHTS["city"] * city_score
                + WEIGHTS["state"] * (1.0 if state_match else 0.0)
                + WEIGHTS["zip"] * zip_score
            )

            # Only keep reasonable candidates
            if name_score >= 0.50:
                results.append(
                    MatchResult(
                        institution=inst,
                        confidence=round(confidence, 3),
                        name_score=round(name_score, 3),
                        city_score=round(city_score, 3),
                        state_match=state_match,
                        method="fuzzy",
                    )
                )

        results.sort(key=lambda r: r.confidence, reverse=True)
        return results[:top_n]

    def classify_match(self, result: MatchResult) -> str:
        """Classify a match result into an action."""
        if result.confidence >= AUTO_APPROVE_THRESHOLD:
            return "auto_approve"
        elif result.confidence >= REVIEW_THRESHOLD:
            return "human_review"
        else:
            return "reject"


# ---------------------------------------------------------------------------
# Resolve "school at date X" given a partner payload
# ---------------------------------------------------------------------------


def resolve_school_at_date(
    partner_code: str,
    partner_name: str,
    transcript_date: str,
    crosswalks: list[dict],
    versions: list[dict],
) -> Optional[dict]:
    """Resolve which institution (and its name at the time) matches a partner
    payload for a specific transcript date.

    This is the core function that answers: "What was this school when this
    transcript was issued?"

    Args:
        partner_code: The partner's identifier for the school
        partner_name: The partner's name for the school (for fuzzy fallback)
        transcript_date: ISO date string (e.g. '2011-06-15')
        crosswalks: List of crosswalk dicts with keys:
            partner_institution_code, institution_id, confidence_score, review_status
        versions: List of institution_version dicts with keys:
            institution_id, name, city, state, valid_from, valid_to

    Returns:
        Dict with institution_id, name_at_date, confidence, or None if no match.
    """
    # Step 1: Find approved crosswalk entries for this partner code
    matched_crosswalks = [
        cw
        for cw in crosswalks
        if cw["partner_institution_code"] == partner_code
        and cw["review_status"] == "approved"
    ]

    if not matched_crosswalks:
        return None

    # Step 2: For each matched institution, find the version active at transcript_date
    for cw in sorted(matched_crosswalks, key=lambda c: c["confidence_score"], reverse=True):
        inst_id = cw["institution_id"]
        for ver in versions:
            if (
                ver["institution_id"] == inst_id
                and ver["valid_from"] <= transcript_date
                and transcript_date < ver["valid_to"]
            ):
                return {
                    "institution_id": inst_id,
                    "name_at_date": ver["name"],
                    "current_version_city": ver.get("city", ""),
                    "current_version_state": ver.get("state", ""),
                    "confidence": cw["confidence_score"],
                    "transcript_date": transcript_date,
                }

    return None


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Sample institution corpus
    corpus = [
        Institution("inst-001", "Lincoln High School", "CA", "Los Angeles", "90001"),
        Institution("inst-002", "Saint Mary's Academy", "CA", "San Francisco", "94102"),
        Institution("inst-003", "George Washington Carver Science and Technology High School", "CA", "Los Angeles", "90011"),
        Institution("inst-004", "Mount Vernon Senior High School", "NY", "Mount Vernon", "10550"),
        Institution("inst-005", "Roosevelt High School", "CA", "Los Angeles", "90023"),
    ]

    matcher = InstitutionMatcher(corpus)

    # Test cases: noisy partner names
    test_cases = [
        ("St. Mary's H.S.", "CA", "San Francisco"),
        ("Mt. Vernon Sr High", "NY", ""),
        ("Roos3velt H.S.", "CA", "Los Angeles"),         # OCR typo
        ("G.W. Carver Sci & Tech", "CA", "Los Angeles"),  # Abbreviated
        ("Lincoln HS", "CA", "Los Angeles"),
    ]

    print("=" * 80)
    print("INSTITUTION MATCHING DEMO")
    print("=" * 80)

    for name, state, city in test_cases:
        print(f"\nInput: '{name}' | State: {state} | City: {city}")
        print(f"Normalized: '{normalize_name(name)}'")
        results = matcher.match(name, state=state, city=city)
        if results:
            top = results[0]
            action = matcher.classify_match(top)
            print(f"  Best match: {top.institution.name}")
            print(f"  Confidence: {top.confidence:.3f} (name: {top.name_score:.3f}, city: {top.city_score:.3f})")
            print(f"  Action: {action}")
        else:
            print("  No match found")

    # Demo: resolve school at date
    print("\n" + "=" * 80)
    print("RESOLVE SCHOOL AT DATE DEMO")
    print("=" * 80)

    sample_crosswalks = [
        {
            "partner_institution_code": "P-100",
            "institution_id": "inst-001",
            "confidence_score": 0.95,
            "review_status": "approved",
        }
    ]

    sample_versions = [
        {
            "institution_id": "inst-001",
            "name": "Lincoln Senior High School",
            "city": "Los Angeles",
            "state": "CA",
            "valid_from": "2000-01-01",
            "valid_to": "2015-08-01",
        },
        {
            "institution_id": "inst-001",
            "name": "Abraham Lincoln High School",
            "city": "Los Angeles",
            "state": "CA",
            "valid_from": "2015-08-01",
            "valid_to": "9999-12-31",
        },
    ]

    # Transcript from 2011 — should get the old name
    result = resolve_school_at_date("P-100", "Lincoln HS", "2011-06-15", sample_crosswalks, sample_versions)
    print(f"\nPartner code: P-100 | Transcript date: 2011-06-15")
    print(f"  Resolved: {result['name_at_date']} (confidence: {result['confidence']})")

    # Same school, transcript from 2020 — should get the new name
    result = resolve_school_at_date("P-100", "Lincoln HS", "2020-06-15", sample_crosswalks, sample_versions)
    print(f"\nPartner code: P-100 | Transcript date: 2020-06-15")
    print(f"  Resolved: {result['name_at_date']} (confidence: {result['confidence']})")
