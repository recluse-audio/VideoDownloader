import argparse
import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

import create_channel_video_url_CSV


def make_fake_youtube_dl(info: dict) -> mock.MagicMock:
    fake_ydl = mock.MagicMock()
    fake_ydl.extract_info.return_value = info
    fake_class = mock.MagicMock()
    fake_class.return_value.__enter__.return_value = fake_ydl
    return fake_class


def make_timestamp(year: int, month: int, day: int) -> float:
    moment = datetime.datetime(year, month, day, tzinfo=datetime.timezone.utc)
    return moment.timestamp()


class TestParseArguments(unittest.TestCase):
    def test_output_flag_sets_output(self) -> None:
        argv = ["create_channel_video_url_CSV.py", "-o", "OUTPUT"]
        with mock.patch.object(sys, "argv", argv):
            args = create_channel_video_url_CSV.parse_arguments()
        self.assertEqual(args.output, "OUTPUT")


class TestPromptMaxCount(unittest.TestCase):
    def test_empty_answer_returns_none(self) -> None:
        with mock.patch("builtins.input", return_value=""):
            count = create_channel_video_url_CSV.prompt_max_count()
        self.assertIsNone(count)

    def test_invalid_answer_asks_again(self) -> None:
        answers = ["abc", "0", "25"]
        with mock.patch("builtins.input", side_effect=answers), mock.patch("builtins.print"):
            count = create_channel_video_url_CSV.prompt_max_count()
        self.assertEqual(count, 25)


class TestPromptDate(unittest.TestCase):
    def test_empty_answer_returns_none(self) -> None:
        with mock.patch("builtins.input", return_value=""):
            date = create_channel_video_url_CSV.prompt_date("Uploaded on or after")
        self.assertIsNone(date)

    def test_invalid_answer_asks_again(self) -> None:
        answers = ["2024-01-01", "20240101"]
        with mock.patch("builtins.input", side_effect=answers), mock.patch("builtins.print"):
            date = create_channel_video_url_CSV.prompt_date("Uploaded on or after")
        self.assertEqual(date, "20240101")


class TestPromptChannelOptions(unittest.TestCase):
    def test_answers_fill_every_option(self) -> None:
        answers = ["https://www.youtube.com/@my", "y", "n", "y", "10", "20240101", "20241231"]
        args = argparse.Namespace(output="OUTPUT")
        with mock.patch("builtins.input", side_effect=answers):
            result = create_channel_video_url_CSV.prompt_channel_options(args)
        self.assertEqual(result.url, "https://www.youtube.com/@my")
        self.assertEqual(result.tabs, ["videos", "streams"])
        self.assertEqual(result.max_count, 10)
        self.assertEqual(result.after, "20240101")
        self.assertEqual(result.before, "20241231")

    def test_empty_url_uses_default_channel(self) -> None:
        answers = ["", "y", "y", "y", "", "", ""]
        args = argparse.Namespace(output="OUTPUT")
        with mock.patch("builtins.input", side_effect=answers):
            result = create_channel_video_url_CSV.prompt_channel_options(args)
        self.assertEqual(result.url, create_channel_video_url_CSV.DEFAULT_CHANNEL_URL)


class TestReadChannelLabel(unittest.TestCase):
    def test_handle_url_with_tab_gives_handle(self) -> None:
        label = create_channel_video_url_CSV.read_channel_label("https://www.youtube.com/@my/videos/")
        self.assertEqual(label, "@my")

    def test_channel_id_url_gives_id(self) -> None:
        label = create_channel_video_url_CSV.read_channel_label("https://www.youtube.com/channel/UCabc123")
        self.assertEqual(label, "UCabc123")


class TestBuildTabUrls(unittest.TestCase):
    def test_appends_each_tab(self) -> None:
        tab_urls = create_channel_video_url_CSV.build_tab_urls("https://www.youtube.com/@my/", ["videos", "shorts"])
        expected = {
            "videos": "https://www.youtube.com/@my/videos",
            "shorts": "https://www.youtube.com/@my/shorts",
        }
        self.assertEqual(tab_urls, expected)

    def test_replaces_existing_tab(self) -> None:
        tab_urls = create_channel_video_url_CSV.build_tab_urls("https://www.youtube.com/@my/videos", ["streams"])
        expected = {"streams": "https://www.youtube.com/@my/streams"}
        self.assertEqual(tab_urls, expected)


class TestListTabEntries(unittest.TestCase):
    def test_sets_flat_and_playlistend_and_approximate_date(self) -> None:
        info = {"entries": [{"id": "a"}]}
        fake_class = make_fake_youtube_dl(info)
        with mock.patch.object(create_channel_video_url_CSV.yt_dlp, "YoutubeDL", fake_class):
            entries = create_channel_video_url_CSV.list_tab_entries("https://www.youtube.com/@my/videos", 5)
        ydl_opts = fake_class.call_args.args[0]
        self.assertEqual(ydl_opts["extract_flat"], "in_playlist")
        self.assertEqual(ydl_opts["playlistend"], 5)
        self.assertEqual(ydl_opts["extractor_args"]["youtubetab"]["approximate_date"], ["true"])
        self.assertEqual(entries, [{"id": "a"}])

    def test_no_max_count_omits_playlistend(self) -> None:
        info = {"entries": []}
        fake_class = make_fake_youtube_dl(info)
        with mock.patch.object(create_channel_video_url_CSV.yt_dlp, "YoutubeDL", fake_class):
            create_channel_video_url_CSV.list_tab_entries("https://www.youtube.com/@my/videos", None)
        ydl_opts = fake_class.call_args.args[0]
        self.assertNotIn("playlistend", ydl_opts)


class TestReadUploadDate(unittest.TestCase):
    def test_timestamp_becomes_yyyymmdd(self) -> None:
        entry = {"timestamp": make_timestamp(2024, 3, 5)}
        upload_date = create_channel_video_url_CSV.read_upload_date(entry)
        self.assertEqual(upload_date, "20240305")

    def test_missing_timestamp_is_empty(self) -> None:
        upload_date = create_channel_video_url_CSV.read_upload_date({})
        self.assertEqual(upload_date, "")


class TestFilterByDate(unittest.TestCase):
    def test_keeps_inside_range_and_undated(self) -> None:
        old = {"timestamp": make_timestamp(2023, 1, 1)}
        inside = {"timestamp": make_timestamp(2024, 6, 1)}
        new = {"timestamp": make_timestamp(2025, 1, 1)}
        undated = {"title": "undated"}
        kept = create_channel_video_url_CSV.filter_by_date([old, inside, new, undated], "20240101", "20241231")
        self.assertEqual(kept, [inside, undated])

    def test_no_limits_keeps_all(self) -> None:
        old = {"timestamp": make_timestamp(2023, 1, 1)}
        new = {"timestamp": make_timestamp(2025, 1, 1)}
        kept = create_channel_video_url_CSV.filter_by_date([old, new], None, None)
        self.assertEqual(kept, [old, new])


class TestBuildRows(unittest.TestCase):
    def test_row_has_every_column(self) -> None:
        entry = {
            "title": "Title",
            "url": "https://www.youtube.com/watch?v=a",
            "duration": 61,
            "availability": "public",
            "timestamp": make_timestamp(2024, 3, 5),
        }
        rows = create_channel_video_url_CSV.build_rows("shorts", [entry])
        expected = {
            "tab": "shorts",
            "title": "Title",
            "url": "https://www.youtube.com/watch?v=a",
            "duration": 61,
            "upload_date": "20240305",
            "availability": "public",
        }
        self.assertEqual(rows, [expected])


class TestWriteCsv(unittest.TestCase):
    def test_writes_header_and_rows(self) -> None:
        row = {
            "tab": "videos",
            "title": "Title",
            "url": "https://www.youtube.com/watch?v=a",
            "duration": 61,
            "upload_date": "20240305",
            "availability": "public",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = os.path.join(temp_dir, "CHANNELS", "My", "My.csv")
            create_channel_video_url_CSV.write_csv([row], csv_path)
            with open(csv_path, newline="", encoding="utf-8") as csv_file:
                text = csv_file.read()
        lines = text.splitlines()
        expected = [
            "tab,title,url,duration,upload_date,availability",
            "videos,Title,https://www.youtube.com/watch?v=a,61,20240305,public",
        ]
        self.assertEqual(lines, expected)


def make_main_args(tabs: list[str]) -> argparse.Namespace:
    return argparse.Namespace(
        output="OUT",
        url="https://www.youtube.com/@my",
        tabs=tabs,
        max_count=None,
        after=None,
        before=None,
    )


class TestMain(unittest.TestCase):
    def run_main(self, tabs: list[str], entries_per_tab: list) -> mock.MagicMock:
        parsed = argparse.Namespace(output="OUT")
        args = make_main_args(tabs)
        with mock.patch.object(create_channel_video_url_CSV, "parse_arguments", return_value=parsed), \
                mock.patch.object(create_channel_video_url_CSV, "prompt_channel_options", return_value=args), \
                mock.patch.object(create_channel_video_url_CSV, "list_tab_entries", side_effect=entries_per_tab), \
                mock.patch.object(create_channel_video_url_CSV, "write_csv") as fake_write_csv, \
                mock.patch("builtins.print"):
            create_channel_video_url_CSV.main()
        return fake_write_csv

    def test_writes_csv_under_channel_handle(self) -> None:
        entry = {"title": "Title", "url": "https://www.youtube.com/watch?v=a"}
        fake_write_csv = self.run_main(["videos", "shorts"], [[entry], [entry]])
        rows = fake_write_csv.call_args.args[0]
        csv_path = fake_write_csv.call_args.args[1]
        expected_path = os.path.join("OUT", "CHANNELS", "@my", "@my.csv")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["tab"], "videos")
        self.assertEqual(rows[1]["tab"], "shorts")
        self.assertEqual(csv_path, expected_path)

    def test_failed_tab_is_skipped(self) -> None:
        entry = {"title": "Title", "url": "https://www.youtube.com/watch?v=a"}
        error = create_channel_video_url_CSV.yt_dlp.utils.DownloadError("no videos tab")
        fake_write_csv = self.run_main(["videos", "shorts"], [error, [entry]])
        rows = fake_write_csv.call_args.args[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tab"], "shorts")

    def test_no_tabs_skips_write(self) -> None:
        fake_write_csv = self.run_main([], [])
        fake_write_csv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
