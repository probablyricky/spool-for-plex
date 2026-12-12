import unittest

from spool_for_plex.doesthedogdie import DoesTheDogDieClient, choose_best_item, ratings_for_episode, summarize_topic_stats


class DoesTheDogDieTests(unittest.TestCase):
    def test_choose_best_item_prefers_exact_title_and_year(self):
        items = [
            {"name": "Example", "releaseYear": 1999},
            {"name": "Example", "releaseYear": 2020},
            {"name": "Example Returns", "releaseYear": 2020},
        ]
        self.assertIs(choose_best_item(items, "Example", 2020), items[1])

    def test_summarize_topic_stats_is_broad_and_spoiler_safe(self):
        item = {
            "topicItemStats": [
                {"topicId": 1, "topicName": "a dog dies", "yesSum": 10, "noSum": 1, "numComments": 3},
                {"topicId": 2, "topicName": "jump scares", "yesSum": 5, "noSum": 4, "numComments": 1},
                {"topicId": 3, "topicName": "not enough evidence", "yesSum": 1, "noSum": 8, "numComments": 0},
            ]
        }
        topics = summarize_topic_stats(item)
        self.assertEqual([topic["topic_name"] for topic in topics], ["a dog dies", "jump scares"])
        self.assertEqual(topics[0]["confidence"], "strong")
        self.assertEqual(topics[1]["confidence"], "mixed")

    def test_ratings_for_episode_filters_indexes(self):
        ratings = [
            {"id": 1, "index1": 2, "index2": 7},
            {"id": 2, "index1": 2, "index2": 8},
            {"id": 3, "index1": -1, "index2": -1},
        ]
        self.assertEqual([rating["id"] for rating in ratings_for_episode(ratings, 2, 7)], [1])

    def test_external_guid_outranks_loose_title_match(self):
        items = [
            {"id": 1, "name": "Home Alone 2: Lost in New York", "releaseYear": 1992},
            {"id": 2, "name": "Wrong Match", "releaseYear": 1990, "imdbId": "tt0104431"},
        ]
        chosen = choose_best_item(items, "Home Alone 2", 1992, {"imdb": "imdb://tt0104431"})
        self.assertEqual(chosen["id"], 2)

    def test_search_endpoints_use_documented_parameter_names(self):
        client = DoesTheDogDieClient("test-key")
        calls = []

        def fake_get(path, params=None):
            calls.append((path, params))
            return []

        client._get = fake_get
        client.search_items("Home Alone 2")
        client.search_imdb("imdb://tt0104431")
        client.search_tmdb("tmdb://772")
        self.assertEqual(
            calls,
            [
                ("/items", {"name": "Home Alone 2"}),
                ("/items", {"imdb": "tt0104431"}),
                ("/items", {"tmdb": "772"}),
            ],
        )

    def test_unrelated_search_result_is_not_guessed(self):
        items = [{"id": 1, "name": "Completely Different", "releaseYear": 2001}]
        self.assertIsNone(choose_best_item(items, "Home Alone 2", 1992))


    def test_release_year_alone_is_not_enough_for_sensitive_content_match(self):
        items = [{"id": 1, "name": "Wrong Movie", "releaseYear": 1992}]
        self.assertIsNone(choose_best_item(items, "Home Alone 2", 1992))


if __name__ == "__main__":
    unittest.main()
