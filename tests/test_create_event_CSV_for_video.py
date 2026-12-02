import csv
import json
import os
import tempfile
import unittest
from unittest import mock

import create_event_CSV_for_video

SRT_TEXT = (
    "1\n00:00:01,230 --> 00:00:03,477\nwhen mammoths still\n\n"
    "2\n00:00:03,487 --> 00:00:05,444\nwalked the earth\n\n"
    "3\n00:01:10,000 --> 00:01:12,000\nthe Mammoths died\n"
)


def make_video_folder(videos_dir: str, title: str, url: str) -> str:
    video_dir = os.path.join(videos_dir, title)
    subtitle_dir = os.path.join(video_dir, "SUBTITLE")
    metadata_dir = os.path.join(video_dir, "METADATA")
    os.makedirs(subtitle_dir)
    os.makedirs(metadata_dir)
    srt_path = os.path.join(subtitle_dir, f"{title}.en.srt")
    with open(srt_path, "w", encoding="utf-8") as srt_file:
        srt_file.write(SRT_TEXT)
    info = {"webpage_url": url, "title": title}
    info_path = os.path.join(metadata_dir, f"{title}.info.json")
    with open(info_path, "w", encoding="utf-8") as info_file:
        json.dump(info, info_file)
    return video_dir


def read_csv_rows(csv_path: str) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
    return rows


class TestPromptVideosDir(unittest.TestCase):
    def test_rejects_folder_not_named_videos(self) -> None:
        with tempfile.TemporaryDirectory() as root_dir:
            videos_dir = os.path.join(root_dir, "VIDEOS")
            os.makedirs(videos_dir)
            answers = [root_dir, videos_dir + "/"]
            with mock.patch("builtins.input", side_effect=answers):
                with mock.patch("builtins.print"):
                    result = create_event_CSV_for_video.prompt_videos_dir()
        self.assertEqual(result, videos_dir)


class TestPromptEventType(unittest.TestCase):
    def test_choices_one_and_two_print_coming_soon_and_repeat_menu(self) -> None:
        with mock.patch("builtins.input", side_effect=["1", "2", "3"]):
            with mock.patch("builtins.print") as fake_print:
                result = create_event_CSV_for_video.prompt_event_type()
        self.assertEqual(result, "caption")
        printed = []
        for call in fake_print.call_args_list:
            printed.append(call.args[0])
        coming_soon = "Video/Audio event detection not ready, coming soon"
        self.assertEqual(printed.count(coming_soon), 2)
        self.assertEqual(printed.count("[3] Caption"), 3)


class TestPromptPhrase(unittest.TestCase):
    def test_repeats_on_empty_and_strips_answer(self) -> None:
        with mock.patch("builtins.input", side_effect=["", "  the earth  "]):
            result = create_event_CSV_for_video.prompt_phrase()
        self.assertEqual(result, "the earth")


class TestPromptSpanSeconds(unittest.TestCase):
    def test_empty_answer_returns_default(self) -> None:
        with mock.patch("builtins.input", side_effect=[""]):
            result = create_event_CSV_for_video.prompt_span_seconds(5)
        self.assertEqual(result, 5)

    def test_repeats_until_whole_number(self) -> None:
        with mock.patch("builtins.input", side_effect=["x", "7"]):
            with mock.patch("builtins.print"):
                result = create_event_CSV_for_video.prompt_span_seconds(5)
        self.assertEqual(result, 7)


class TestParseSrtSeconds(unittest.TestCase):
    def test_reads_hours_minutes_seconds_and_millis(self) -> None:
        result = create_event_CSV_for_video.parse_srt_seconds(" 01:02:03,450 ")
        self.assertAlmostEqual(result, 3723.45)


class TestFormatClock(unittest.TestCase):
    def test_drops_fraction_and_pads_fields(self) -> None:
        result = create_event_CSV_for_video.format_clock(3723.9)
        self.assertEqual(result, "01:02:03")


class TestFindCueIndex(unittest.TestCase):
    def test_returns_last_cue_starting_at_or_under_offset(self) -> None:
        cue_offsets = [0, 20, 40]
        self.assertEqual(create_event_CSV_for_video.find_cue_index(cue_offsets, 0), 0)
        self.assertEqual(create_event_CSV_for_video.find_cue_index(cue_offsets, 25), 1)
        self.assertEqual(create_event_CSV_for_video.find_cue_index(cue_offsets, 45), 2)


class TestFindPhraseRanges(unittest.TestCase):
    def test_phrase_across_two_cues_spans_both(self) -> None:
        cues = create_event_CSV_for_video.read_srt_cues(SRT_TEXT)
        ranges = create_event_CSV_for_video.find_phrase_ranges(cues, "still walked", 5)
        self.assertEqual(len(ranges), 1)
        self.assertAlmostEqual(ranges[0][0], 0.0)
        self.assertAlmostEqual(ranges[0][1], 10.444)

    def test_matches_whole_words_ignoring_case(self) -> None:
        cues = create_event_CSV_for_video.read_srt_cues(SRT_TEXT)
        ranges = create_event_CSV_for_video.find_phrase_ranges(cues, "mammoths", 2)
        self.assertEqual(len(ranges), 2)
        self.assertAlmostEqual(ranges[1][0], 68.0)
        self.assertAlmostEqual(ranges[1][1], 74.0)
        partial_ranges = create_event_CSV_for_video.find_phrase_ranges(cues, "mammoth", 2)
        self.assertEqual(len(partial_ranges), 0)


class TestReadVideoInfo(unittest.TestCase):
    def test_reads_url_and_title_from_info_json(self) -> None:
        with tempfile.TemporaryDirectory() as videos_dir:
            video_dir = make_video_folder(videos_dir, "Mammoths", "https://example.com/m")
            result = create_event_CSV_for_video.read_video_info(video_dir)
        self.assertEqual(result, ("https://example.com/m", "Mammoths"))

    def test_missing_metadata_returns_folder_name(self) -> None:
        with tempfile.TemporaryDirectory() as videos_dir:
            video_dir = os.path.join(videos_dir, "Bare")
            os.makedirs(video_dir)
            result = create_event_CSV_for_video.read_video_info(video_dir)
        self.assertEqual(result, ("", "Bare"))


class TestBuildEventRow(unittest.TestCase):
    def test_row_has_url_and_clock_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as videos_dir:
            video_dir = make_video_folder(videos_dir, "Mammoths", "https://example.com/m")
            row = create_event_CSV_for_video.build_event_row(video_dir, "mammoths", 2)
        expected = {
            "url": "https://example.com/m",
            "title": "Mammoths",
            "words": "mammoths",
            "match_count": 2,
            "ranges": "00:00:00-00:00:05;00:01:08-00:01:14",
        }
        self.assertEqual(row, expected)

    def test_folder_without_srt_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as videos_dir:
            video_dir = os.path.join(videos_dir, "Bare")
            os.makedirs(video_dir)
            row = create_event_CSV_for_video.build_event_row(video_dir, "mammoths", 2)
        self.assertIsNone(row)


class TestNameEventCsv(unittest.TestCase):
    def test_replaces_unsafe_characters(self) -> None:
        result = create_event_CSV_for_video.name_event_csv("Walked the Earth!")
        self.assertEqual(result, "Walked_the_Earth.csv")


class TestWriteEventCsv(unittest.TestCase):
    def test_creates_folder_and_writes_header_and_rows(self) -> None:
        row = {"url": "u", "title": "t", "words": "w", "match_count": 1, "ranges": "00:00:00-00:00:05"}
        with tempfile.TemporaryDirectory() as root_dir:
            csv_path = os.path.join(root_dir, "EVENTS", "w.csv")
            create_event_CSV_for_video.write_event_csv(csv_path, [row])
            rows = read_csv_rows(csv_path)
        self.assertEqual(list(rows[0].keys()), create_event_CSV_for_video.CSV_COLUMNS)
        self.assertEqual(rows[0]["ranges"], "00:00:00-00:00:05")


class TestAnalyzeChannelSubtitles(unittest.TestCase):
    def test_writes_one_csv_per_video_folder(self) -> None:
        with tempfile.TemporaryDirectory() as videos_dir:
            first_dir = make_video_folder(videos_dir, "First", "https://example.com/1")
            make_video_folder(videos_dir, "Second", "https://example.com/2")
            stray_path = os.path.join(videos_dir, "stray.txt")
            with open(stray_path, "w", encoding="utf-8") as stray_file:
                stray_file.write("x")
            rows = create_event_CSV_for_video.analyze_channel_subtitles(videos_dir, "mammoths", 2)
            first_csv_path = os.path.join(first_dir, "SUBTITLE", "EVENTS", "mammoths.csv")
            first_rows = read_csv_rows(first_csv_path)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(first_rows), 1)
        self.assertEqual(first_rows[0]["url"], "https://example.com/1")


class TestMain(unittest.TestCase):
    def test_writes_combined_csv_and_prints_match_total(self) -> None:
        with tempfile.TemporaryDirectory() as channel_dir:
            videos_dir = os.path.join(channel_dir, "VIDEOS")
            make_video_folder(videos_dir, "First", "https://example.com/1")
            make_video_folder(videos_dir, "Second", "https://example.com/2")
            answers = [videos_dir, "3", "mammoths", "2"]
            with mock.patch("builtins.input", side_effect=answers):
                with mock.patch("builtins.print") as fake_print:
                    create_event_CSV_for_video.main()
            combined_path = os.path.join(channel_dir, "EVENTS", "mammoths.csv")
            combined_rows = read_csv_rows(combined_path)
        self.assertEqual(len(combined_rows), 2)
        printed = []
        for call in fake_print.call_args_list:
            printed.append(call.args[0])
        self.assertIn('4 matches to "mammoths"', printed)
