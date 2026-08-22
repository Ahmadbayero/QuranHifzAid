import asyncio
import unittest

from api.quran_foundation import QuranFoundationClient, QuranFoundationError


class QuranFoundationClientTests(unittest.TestCase):
    def test_transform_page_keeps_canonical_line_and_word_metadata(self):
        payload = {
            "verses": [
                {
                    "verse_key": "1:1",
                    "chapter_id": 1,
                    "verse_number": 1,
                    "juz_number": 1,
                    "hizb_number": 1,
                    "words": [
                        {
                            "position": 1,
                            "page_number": 1,
                            "line_number": 9,
                            "char_type_name": "word",
                            "code_v2": "&#xFBC1;",
                            "text_qpc_hafs": "بِسۡمِ",
                            "text_uthmani_simple": "بسم",
                        },
                        {
                            "position": 5,
                            "page_number": 1,
                            "line_number": 9,
                            "char_type_name": "end",
                            "text_qpc_hafs": "١",
                        },
                    ],
                },
            ],
        }

        page = QuranFoundationClient._transform_page(1, payload)

        self.assertEqual(page["page_number"], 1)
        self.assertEqual(page["mushaf_id"], 1)
        self.assertTrue(page["font_url"].endswith("/p1.woff2"))
        self.assertEqual(page["verses"][0]["verse_key"], "1:1")
        self.assertEqual(page["verses"][0]["words"][0], {
            "position": 1,
            "line_number": 9,
            "char_type_name": "word",
            "code_v2": "﯁",
            "text_qpc_hafs": "بِسۡمِ",
            "text_uthmani_simple": "بسم",
        })
        self.assertEqual(page["verses"][0]["words"][1]["char_type_name"], "end")

    def test_transform_page_drops_words_from_other_pages_and_invalid_lines(self):
        payload = {
            "verses": [
                {
                    "verse_key": "2:5",
                    "words": [
                        {"position": 1, "page_number": 2, "line_number": 15, "code_v2": "a"},
                        {"position": 2, "page_number": 3, "line_number": 1, "code_v2": "b"},
                        {"position": 3, "page_number": 2, "line_number": 16, "code_v2": "c"},
                    ],
                },
            ],
        }

        page = QuranFoundationClient._transform_page(2, payload)

        self.assertEqual([word["position"] for word in page["verses"][0]["words"]], [1])

    def test_transform_page_rejects_empty_pages(self):
        with self.assertRaisesRegex(QuranFoundationError, "empty Mushaf page"):
            QuranFoundationClient._transform_page(1, {"verses": []})

    def test_page_bounds_are_validated_before_network_access(self):
        client = QuranFoundationClient()
        with self.assertRaisesRegex(ValueError, "between 1 and 604"):
            asyncio.run(client.get_page(0))
        with self.assertRaisesRegex(ValueError, "between 1 and 604"):
            asyncio.run(client.get_page(605))


if __name__ == "__main__":
    unittest.main()
