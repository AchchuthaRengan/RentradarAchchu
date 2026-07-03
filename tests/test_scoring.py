import unittest

from core.models import ListingBucket, ListingCandidate
from core.normalizer import normalize_candidate
from core.scoring import score_listing


def scored_text(text):
    return score_listing(normalize_candidate(ListingCandidate(source="manual", raw_text=text)))


class ScoringTests(unittest.TestCase):
    def test_primary_private_room_can_score_perfect(self):
        scored = scored_text(
            "Private room available in fully furnished 3BHK at Prestige Shantiniketan "
            "Whitefield. Rent 19.5k, deposit 60k. 400m from metro. Attached bathroom, "
            "balcony, cook, maid, maintenance included, peaceful spacious gated society."
        )

        self.assertEqual(scored.bucket, ListingBucket.PERFECT)
        self.assertGreaterEqual(scored.score, 92)
        self.assertIn("Primary 3/4BHK shared/private room target", scored.match_reasons)
        self.assertEqual(scored.alert_level.value, "PERFECT")

    def test_rent_above_20k_hard_rejects(self):
        scored = scored_text(
            "Private room in fully furnished 3BHK Whitefield. Rent 21k, deposit 60k."
        )

        self.assertEqual(scored.bucket, ListingBucket.REJECTED)
        self.assertEqual(scored.score, 0)
        self.assertIn("rent above Rs 20k", scored.reject_reasons)

    def test_pg_hostel_double_and_triple_sharing_hard_reject(self):
        for text, reason in (
            ("PG room rent 10k", "PG"),
            ("hostel bed rent 10k", "hostel"),
            ("double sharing room rent 10k", "double sharing"),
            ("triple sharing room rent 10k", "triple sharing"),
        ):
            with self.subTest(text=text):
                scored = scored_text(text)
                self.assertEqual(scored.bucket, ListingBucket.REJECTED)
                self.assertIn(reason, scored.reject_reasons)

    def test_unfurnished_and_semi_furnished_hard_reject(self):
        for text, reason in (
            ("Unfurnished 1BHK rent 18k Whitefield", "unfurnished"),
            ("Semi furnished 1BHK rent 18k Whitefield", "semi furnished"),
        ):
            with self.subTest(text=text):
                scored = scored_text(text)
                self.assertEqual(scored.bucket, ListingBucket.REJECTED)
                self.assertIn(reason, scored.reject_reasons)

    def test_missing_deposit_lowers_score_but_does_not_crash_or_reject(self):
        scored = scored_text(
            "Private room in fully furnished 3BHK Whitefield. Rent 19k. "
            "Near ITPL, spacious, attached bathroom."
        )

        self.assertNotEqual(scored.bucket, ListingBucket.REJECTED)
        self.assertIn("Ask deposit", scored.ask_prompts)

    def test_missing_metro_distance_adds_verify_prompt(self):
        scored = scored_text(
            "Private room in fully furnished 3BHK Whitefield. Rent 19k, deposit 60k."
        )

        self.assertIn("Verify metro distance", scored.ask_prompts)

    def test_fully_furnished_1bhk_fallback_scores_good_or_better(self):
        scored = scored_text(
            "Fully furnished 1BHK in Hoodi. Rent Rs 20000, deposit Rs 60000. "
            "Peaceful spacious apartment, 800m from metro."
        )

        self.assertIn(scored.bucket, {ListingBucket.GOOD, ListingBucket.CALL_NOW})
        self.assertIn("Fallback fully furnished 1BHK target", scored.match_reasons)

    def test_token_or_deposit_before_visit_rejects(self):
        for text, reason in (
            ("Private room rent 15k token before visit", "token before visit"),
            ("Private room rent 15k deposit before visit", "deposit before visit"),
        ):
            with self.subTest(text=text):
                scored = scored_text(text)
                self.assertEqual(scored.bucket, ListingBucket.REJECTED)
                self.assertIn(reason, scored.reject_reasons)


if __name__ == "__main__":
    unittest.main()
