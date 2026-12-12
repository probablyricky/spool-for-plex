import unittest

from spool_for_plex.exporting import csv_safe, letterboxd_csv


class ExportTests(unittest.TestCase):
    def test_csv_safe_neutralizes_spreadsheet_formulas(self):
        self.assertEqual(csv_safe("=cmd"), "'=cmd")
        self.assertEqual(csv_safe("  +SUM(1,2)"), "'  +SUM(1,2)")
        self.assertEqual(csv_safe("normal"), "normal")

    def test_letterboxd_export_uses_diary_columns_and_bookmark_notes(self):
        csv_text = letterboxd_csv(
            [
                {
                    "id": "one",
                    "event": "media_finished",
                    "rating_key": "1",
                    "title": "Example Movie",
                    "created_at": 1770000000,
                }
            ],
            [
                {
                    "rating_key": "1",
                    "reaction": "great",
                    "note": "=not-a-formula after export",
                }
            ],
        )
        lines = csv_text.splitlines()
        self.assertEqual(lines[0], "Letterboxd URI,Title,Year,Directors,Date,Watched Date,Rating10,Rewatch,Tags,Review")
        self.assertIn("Example Movie", lines[1])
        self.assertIn("spoolie,great", lines[1])
        self.assertIn("'=not-a-formula", lines[1])

    def test_letterboxd_export_keeps_repeat_viewings_and_separate_year(self):
        csv_text = letterboxd_csv(
            [
                {
                    "id": "same-transition-bucket",
                    "event": "media_finished",
                    "rating_key": "1",
                    "title": "Example Movie (2024)",
                    "media_title": "Example Movie",
                    "year": 2024,
                    "created_at": 1770000000,
                },
                {
                    "id": "same-transition-bucket",
                    "event": "media_finished",
                    "rating_key": "1",
                    "title": "Example Movie (2024)",
                    "media_title": "Example Movie",
                    "year": 2024,
                    "created_at": 1770003600,
                },
            ],
            [],
        )
        lines = csv_text.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("Example Movie,2024", lines[1])
        self.assertIn("Example Movie,2024", lines[2])

    def test_episode_export_keeps_show_identity(self):
        csv_text = letterboxd_csv(
            [
                {
                    "event": "media_finished",
                    "rating_key": "ep1",
                    "title": "Harbor Lights S01E02 “The Keeper”",
                    "media_title": "The Keeper",
                    "year": 2026,
                    "media_type": "episode",
                    "created_at": 1770000000,
                }
            ],
            [],
        )
        self.assertIn("Harbor Lights S01E02", csv_text)


if __name__ == "__main__":
    unittest.main()
