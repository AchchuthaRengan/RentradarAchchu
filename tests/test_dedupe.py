import unittest

from core.dedupe import attach_external_key, canonicalize_url, external_key_for_candidate
from core.models import ListingCandidate


class DedupeTests(unittest.TestCase):
    def test_canonicalize_url_removes_tracking_noise(self):
        url = "HTTPS://Example.COM/listing/123/?utm_source=x&fbclid=y&keep=1#section"

        self.assertEqual(canonicalize_url(url), "https://example.com/listing/123?keep=1")

    def test_external_key_uses_source_and_canonical_url(self):
        first = ListingCandidate(
            source="RentRadar",
            source_url="https://example.com/listing/123?utm_source=x",
            raw_text="A",
        )
        second = ListingCandidate(
            source="rentradar",
            source_url="https://example.com/listing/123",
            raw_text="Different text",
        )

        self.assertEqual(external_key_for_candidate(first), external_key_for_candidate(second))

    def test_fallback_external_key_is_stable_without_url(self):
        first = ListingCandidate(
            source="manual",
            source_url=None,
            raw_text="Private room available",
            title="Private Room Available",
            rent=19500,
            area="Whitefield",
            society="Prestige Shantiniketan",
            bhk=3,
            listing_type="private_room",
        )
        second = ListingCandidate(
            source="MANUAL",
            source_url=None,
            raw_text="private   room available",
            title="private room available",
            rent=19500,
            area="whitefield",
            society="Prestige Shantiniketan",
            bhk=3,
            listing_type="private_room",
        )

        self.assertEqual(external_key_for_candidate(first), external_key_for_candidate(second))

    def test_attach_external_key_preserves_existing_key(self):
        candidate = ListingCandidate(source="manual", raw_text="x", external_key="existing")

        self.assertIs(attach_external_key(candidate), candidate)
        self.assertEqual(candidate.external_key, "existing")


if __name__ == "__main__":
    unittest.main()
