"""Tests for the institution matching engine."""

import unittest
from matcher import Institution, InstitutionMatcher, normalize_name, resolve_school_at_date


class TestNormalization(unittest.TestCase):
    def test_abbreviation_expansion(self):
        assert normalize_name("St. Mary's H.S.") == "saint mary s high school"

    def test_mount_abbreviation(self):
        assert normalize_name("Mt. Vernon Sr High") == "mount vernon senior high"

    def test_ampersand(self):
        assert normalize_name("Sci & Tech") == "science and technology"

    def test_punctuation_removal(self):
        assert normalize_name("O'Brien-Smith H.S.") == "o brien smith high school"

    def test_whitespace_collapse(self):
        assert normalize_name("  Lincoln   High  ") == "lincoln high"


class TestMatching(unittest.TestCase):
    def setUp(self):
        self.corpus = [
            Institution("inst-001", "Lincoln High School", "CA", "Los Angeles", "90001"),
            Institution("inst-002", "Saint Mary's Academy", "CA", "San Francisco", "94102"),
            Institution("inst-003", "Roosevelt High School", "CA", "Los Angeles", "90023"),
            Institution("inst-004", "Mount Vernon Senior High School", "NY", "Mount Vernon", "10550"),
        ]
        self.matcher = InstitutionMatcher(self.corpus)

    def test_exact_name(self):
        results = self.matcher.match("Lincoln High School", state="CA", city="Los Angeles")
        assert results[0].institution.institution_id == "inst-001"
        assert results[0].confidence >= 0.90

    def test_abbreviated_name(self):
        results = self.matcher.match("St. Mary's H.S.", state="CA", city="San Francisco")
        assert results[0].institution.institution_id == "inst-002"

    def test_abbreviated_mount(self):
        results = self.matcher.match("Mt. Vernon Sr High", state="NY")
        assert results[0].institution.institution_id == "inst-004"

    def test_state_filtering(self):
        results = self.matcher.match("Lincoln High School", state="NY")
        # Should not return CA schools when filtering by NY
        for r in results:
            assert r.institution.state == "NY" or r.confidence < 0.5

    def test_no_match(self):
        results = self.matcher.match("Completely Unknown School XYZ", state="ZZ")
        assert len(results) == 0

    def test_ceeb_exact_match(self):
        self.corpus[0].ceeb_code = "050001"
        matcher = InstitutionMatcher(self.corpus)
        results = matcher.match("Whatever Name", ceeb_code="050001")
        assert results[0].institution.institution_id == "inst-001"
        assert results[0].confidence == 0.99


class TestResolveSchoolAtDate(unittest.TestCase):
    def setUp(self):
        self.crosswalks = [
            {
                "partner_institution_code": "P-100",
                "institution_id": "inst-001",
                "confidence_score": 0.95,
                "review_status": "approved",
            }
        ]
        self.versions = [
            {
                "institution_id": "inst-001",
                "name": "Old Name High School",
                "city": "Springfield",
                "state": "IL",
                "valid_from": "2000-01-01",
                "valid_to": "2015-08-01",
            },
            {
                "institution_id": "inst-001",
                "name": "New Name High School",
                "city": "Springfield",
                "state": "IL",
                "valid_from": "2015-08-01",
                "valid_to": "9999-12-31",
            },
        ]

    def test_resolves_old_name(self):
        result = resolve_school_at_date("P-100", "whatever", "2011-06-15", self.crosswalks, self.versions)
        assert result is not None
        assert result["name_at_date"] == "Old Name High School"

    def test_resolves_new_name(self):
        result = resolve_school_at_date("P-100", "whatever", "2020-01-01", self.crosswalks, self.versions)
        assert result is not None
        assert result["name_at_date"] == "New Name High School"

    def test_no_crosswalk(self):
        result = resolve_school_at_date("P-999", "whatever", "2020-01-01", self.crosswalks, self.versions)
        assert result is None

    def test_rejected_crosswalk(self):
        crosswalks = [{**self.crosswalks[0], "review_status": "rejected"}]
        result = resolve_school_at_date("P-100", "whatever", "2020-01-01", crosswalks, self.versions)
        assert result is None


if __name__ == "__main__":
    unittest.main()
