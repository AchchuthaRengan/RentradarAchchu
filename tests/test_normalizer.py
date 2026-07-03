import unittest

from core.models import ListingCandidate
from core.normalizer import (
    detect_bonus_signals,
    detect_furnishing,
    detect_listing_type,
    detect_rejection_signals,
    normalize_candidate,
    parse_bhk,
    parse_deposit,
    parse_rent,
)


class NormalizerTests(unittest.TestCase):
    def test_parse_rent_formats(self):
        cases = {
            "Rent 20k near ITPL": 20000,
            "Rent 20 k near ITPL": 20000,
            "Monthly rent 19.5k": 19500,
            "Rent ₹20,000": 20000,
            "Rent Rs 20000": 20000,
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_rent(text), expected)

    def test_deposit_is_not_confused_with_rent(self):
        text = "Private room available. Rent 19k, deposit 60k. Fully furnished 3BHK."

        self.assertEqual(parse_rent(text), 19000)
        self.assertEqual(parse_deposit(text), 60000)

    def test_currency_deposit_after_amount_is_not_rent(self):
        text = "Security ₹60,000 deposit. Rent ₹19,500 in Whitefield."

        self.assertEqual(parse_deposit(text), 60000)
        self.assertEqual(parse_rent(text), 19500)

    def test_missing_deposit_returns_none(self):
        self.assertIsNone(parse_deposit("Rent 19k fully furnished room near ITPL"))

    def test_parse_bhk_and_listing_type(self):
        text = "Private room available in fully furnished 4 BHK flatmate replacement"

        self.assertEqual(parse_bhk(text), 4)
        self.assertEqual(detect_listing_type(text), "private_room")

    def test_detect_furnishing_precedence(self):
        self.assertEqual(detect_furnishing("semi furnished 2BHK"), "semi furnished")
        self.assertEqual(detect_furnishing("unfurnished flat"), "unfurnished")
        self.assertEqual(detect_furnishing("fully furnished room"), "fully furnished")

    def test_detect_rejection_and_bonus_signals(self):
        text = (
            "No PG. Double sharing hostel style. Token before visit. "
            "Attached bathroom, balcony, cook, maid, maintenance included."
        )

        rejects = detect_rejection_signals(text)
        bonuses = detect_bonus_signals(text)

        self.assertIn("PG", rejects)
        self.assertIn("double sharing", rejects)
        self.assertIn("hostel", rejects)
        self.assertIn("token before visit", rejects)
        self.assertIn("attached bathroom", bonuses)
        self.assertIn("balcony", bonuses)
        self.assertIn("cook", bonuses)
        self.assertIn("maid", bonuses)

    def test_normalize_candidate_fills_structured_fields(self):
        candidate = ListingCandidate(
            source="facebook_manual",
            source_url=None,
            raw_text=(
                "Private room in Prestige Shantiniketan, Whitefield. "
                "Fully furnished 3BHK. Rent 19.5k, deposit 60k. "
                "700m from metro. Maid and cook available."
            ),
        )

        normalized = normalize_candidate(candidate)

        self.assertEqual(normalized.rent, 19500)
        self.assertEqual(normalized.deposit, 60000)
        self.assertEqual(normalized.bhk, 3)
        self.assertEqual(normalized.furnishing, "fully furnished")
        self.assertEqual(normalized.listing_type, "private_room")
        self.assertEqual(normalized.area, "Whitefield")
        self.assertEqual(normalized.metro_walk_km, 0.7)
        self.assertTrue(normalized.raw_payload["is_fully_furnished"])
        self.assertIn("cook", normalized.raw_payload["bonus_signals"])
        self.assertIn("maid", normalized.raw_payload["bonus_signals"])


if __name__ == "__main__":
    unittest.main()
