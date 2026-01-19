import unittest
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime, timezone, timedelta
import orcid_to_bluesky


class TestFetchOrcidName(unittest.TestCase):
    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_orcid_name_success(self, mock_get):
        """Test successful name retrieval from ORCID API."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "name": {
                "given-names": {"value": "Jane"},
                "family-name": {"value": "Doe"},
            }
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = orcid_to_bluesky.fetch_orcid_name("0000-0000-0000-0001")
        self.assertEqual(result, "Jane Doe")

    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_orcid_name_partial(self, mock_get):
        """Test name retrieval with only given name."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "name": {
                "given-names": {"value": "Jane"},
                "family-name": None,
            }
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = orcid_to_bluesky.fetch_orcid_name("0000-0000-0000-0001")
        self.assertEqual(result, "Jane")

    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_orcid_name_failure(self, mock_get):
        """Test fallback when API call fails."""
        mock_get.side_effect = Exception("API Error")

        result = orcid_to_bluesky.fetch_orcid_name("0000-0000-0000-0001")
        self.assertEqual(result, "0000-0000-0000-0001")


class TestFetchWorks(unittest.TestCase):
    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_works_success(self, mock_get):
        """Test successful works retrieval."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "group": [
                {"work-summary": [{"put-code": "123"}]},
                {"work-summary": [{"put-code": "456"}]},
            ]
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = orcid_to_bluesky.fetch_works("0000-0000-0000-0001")
        self.assertEqual(len(result), 2)

    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_works_failure(self, mock_get):
        """Test handling of API failure."""
        mock_get.side_effect = Exception("API Error")

        result = orcid_to_bluesky.fetch_works("0000-0000-0000-0001")
        self.assertEqual(result, [])


class TestFetchWorkDetail(unittest.TestCase):
    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_work_detail_success(self, mock_get):
        """Test successful work detail retrieval."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "contributors": {
                "contributor": [
                    {"contributor-orcid": {"path": "0000-0000-0000-0001"}},
                    {"contributor-orcid": {"path": "0000-0000-0000-0002"}},
                ]
            }
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = orcid_to_bluesky.fetch_work_detail("0000-0000-0000-0001", "123")
        self.assertIsNotNone(result)
        self.assertIn("contributors", result)

    @patch("orcid_to_bluesky.requests.get")
    def test_fetch_work_detail_failure(self, mock_get):
        """Test handling of API failure."""
        mock_get.side_effect = Exception("API Error")

        result = orcid_to_bluesky.fetch_work_detail("0000-0000-0000-0001", "123")
        self.assertIsNone(result)


class TestExtractContributorOrcids(unittest.TestCase):
    def test_extract_contributor_orcids_success(self):
        """Test extracting ORCID IDs from contributors."""
        work_detail = {
            "contributors": {
                "contributor": [
                    {"contributor-orcid": {"path": "0000-0000-0000-0001"}},
                    {"contributor-orcid": {"path": "0000-0000-0000-0002"}},
                    {"contributor-orcid": None},  # No ORCID
                ]
            }
        }

        result = orcid_to_bluesky.extract_contributor_orcids(work_detail)
        self.assertEqual(len(result), 2)
        self.assertIn("0000-0000-0000-0001", result)
        self.assertIn("0000-0000-0000-0002", result)

    def test_extract_contributor_orcids_empty(self):
        """Test with no contributors."""
        work_detail = {"contributors": {}}
        result = orcid_to_bluesky.extract_contributor_orcids(work_detail)
        self.assertEqual(result, [])

    def test_extract_contributor_orcids_none(self):
        """Test with None work detail."""
        result = orcid_to_bluesky.extract_contributor_orcids(None)
        self.assertEqual(result, [])


class TestFilterRecent(unittest.TestCase):
    def test_filter_recent_within_range(self):
        """Test filtering works within date range."""
        _ = int(datetime.now(timezone.utc).timestamp() * 1000)
        yesterday_ts = int(
            (datetime.now(timezone.utc) - timedelta(days=1)).timestamp() * 1000
        )

        groups = [
            {
                "work-summary": [
                    {
                        "put-code": "123",
                        "created-date": {"value": str(yesterday_ts)},
                        "title": {"title": {"value": "Recent Paper"}},
                        "external-ids": {
                            "external-id": [
                                {
                                    "external-id-type": "doi",
                                    "external-id-value": "10.1234/test",
                                }
                            ]
                        },
                    }
                ]
            }
        ]

        result = orcid_to_bluesky.filter_recent(groups, days=7, orcid_id="0000-0000-0000-0001")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Recent Paper")
        self.assertEqual(result[0]["url"], "https://doi.org/10.1234/test")
        self.assertEqual(result[0]["put_code"], "123")
        self.assertEqual(result[0]["source_orcid"], "0000-0000-0000-0001")

    def test_filter_recent_outside_range(self):
        """Test filtering excludes old works."""
        old_ts = int(
            (datetime.now(timezone.utc) - timedelta(days=100)).timestamp() * 1000
        )

        groups = [
            {
                "work-summary": [
                    {
                        "put-code": "123",
                        "created-date": {"value": str(old_ts)},
                        "title": {"title": {"value": "Old Paper"}},
                        "external-ids": {"external-id": []},
                    }
                ]
            }
        ]

        result = orcid_to_bluesky.filter_recent(groups, days=7, orcid_id="0000-0000-0000-0001")
        self.assertEqual(len(result), 0)


class TestBuildPostBuilder(unittest.TestCase):
    def test_build_post_single_author(self):
        """Test building post with single author."""
        authors = [("Jane Doe", "https://orcid.org/0000-0000-0000-0001")]
        builder = orcid_to_bluesky.build_post_builder(
            author_names=authors,
            title="Test Paper Title",
            doi_url="https://doi.org/10.1234/test",
            hashtags=["#OpenScience"],
        )

        text = builder.build_text()
        self.assertIn("New paper from", text)
        self.assertIn("Test Paper Title", text)
        self.assertIn("https://doi.org/10.1234/test", text)
        self.assertIn("#OpenScience", text)

    def test_build_post_multiple_authors(self):
        """Test building post with multiple authors."""
        authors = [
            ("Jane Doe", "https://orcid.org/0000-0000-0000-0001"),
            ("John Smith", "https://orcid.org/0000-0000-0000-0002"),
            ("Alice Brown", "https://orcid.org/0000-0000-0000-0003"),
        ]
        builder = orcid_to_bluesky.build_post_builder(
            author_names=authors,
            title="Collaborative Paper",
            doi_url=None,
            hashtags=[],
        )

        text = builder.build_text()
        self.assertIn("New paper from", text)
        self.assertIn("Collaborative Paper", text)

    def test_build_post_long_title_truncation(self):
        """Test title truncation for long titles."""
        authors = [("Jane Doe", "https://orcid.org/0000-0000-0000-0001")]
        long_title = "This is a very long title " * 20  # Make it very long

        builder = orcid_to_bluesky.build_post_builder(
            author_names=authors,
            title=long_title,
            doi_url="https://doi.org/10.1234/test",
            hashtags=["#OpenScience", "#Research"],
        )

        text = builder.build_text()
        self.assertLessEqual(len(text), 300)
        self.assertIn("…", text)  # Should contain ellipsis


class TestLoadConfig(unittest.TestCase):
    @patch("builtins.open", unittest.mock.mock_open(read_data="orcid_ids:\n  - 0000-0000-0000-0001\ndays_back: 7\nmax_posts_total: 5"))
    @patch("yaml.safe_load")
    def test_load_config(self, mock_yaml_load):
        """Test loading configuration."""
        mock_yaml_load.return_value = {
            "orcid_ids": ["0000-0000-0000-0001"],
            "days_back": 7,
            "max_posts_total": 5,
        }

        config = orcid_to_bluesky.load_config()
        self.assertIn("orcid_ids", config)
        self.assertEqual(config["days_back"], 7)


if __name__ == "__main__":
    unittest.main()
