import argparse
import os
import sys
import tempfile
import unittest
from unittest import mock

import download


def make_fake_youtube_dl(info: dict) -> mock.MagicMock:
    fake_ydl = mock.MagicMock()
    fake_ydl.extract_info.return_value = info
    fake_class = mock.MagicMock()
    fake_class.return_value.__enter__.return_value = fake_ydl
    return fake_class


def run_download(kind: str, quality: str, lang: str, info: dict) -> tuple[str | None, dict]:
    fake_class = make_fake_youtube_dl(info)
    with mock.patch.object(download.yt_dlp, "YoutubeDL", fake_class):
        result = download.download("https://example.com/v", "OUT", kind, quality, None, None, lang)
    ydl_opts = fake_class.call_args.args[0]
    return result, ydl_opts


class TestDownload(unittest.TestCase):
    def test_audio_kind_adds_mp3_postprocessor(self) -> None:
        result, ydl_opts = run_download("audio", "best", "en", {})
        self.assertEqual(ydl_opts["format"], "bestaudio/best")
        self.assertEqual(ydl_opts["outtmpl"], "OUT/AUDIO/%(title)s.%(ext)s")
        postprocessor = ydl_opts["postprocessors"][0]
        self.assertEqual(postprocessor["key"], "FFmpegExtractAudio")
        self.assertEqual(postprocessor["preferredcodec"], "mp3")

    def test_subtitle_kind_uses_lang(self) -> None:
        result, ydl_opts = run_download("subtitle", "best", "fr", {})
        self.assertEqual(ydl_opts["subtitleslangs"], ["fr"])
        self.assertTrue(ydl_opts["skip_download"])
        self.assertEqual(ydl_opts["outtmpl"], "OUT/SUBTITLE/%(title)s.%(ext)s")

    def test_video_quality_selects_height(self) -> None:
        result, ydl_opts = run_download("video", "720p", "en", {})
        self.assertEqual(ydl_opts["format"], "bestvideo[height<=720]+bestaudio/best[height<=720]")
        self.assertEqual(ydl_opts["outtmpl"], "OUT/VIDEO/%(title)s.%(ext)s")
        self.assertNotIn("postprocessors", ydl_opts)

    def test_returns_requested_download_filepath(self) -> None:
        info = {"requested_downloads": [{"filepath": "OUT/VIDEO/clip.mp4"}]}
        result, ydl_opts = run_download("video", "best", "en", info)
        self.assertEqual(result, "OUT/VIDEO/clip.mp4")

    def test_metadata_kind_writes_info_json_only(self) -> None:
        result, ydl_opts = run_download("metadata", "best", "en", {})
        self.assertTrue(ydl_opts["writeinfojson"])
        self.assertTrue(ydl_opts["skip_download"])
        self.assertEqual(ydl_opts["outtmpl"], "OUT/METADATA/%(title)s.%(ext)s")
        self.assertIsNone(result)


def make_args(url: str | None, kinds: list[str]) -> argparse.Namespace:
    args = argparse.Namespace()
    args.url = url
    args.output = "."
    args.kinds = kinds
    args.quality = "best"
    args.browser = None
    args.time = None
    args.lang = "en"
    args.sleep = 10
    args.rows = None
    return args


def parse_command_line(argv: list[str]) -> argparse.Namespace:
    with mock.patch.object(sys, "argv", argv):
        args = download.parse_arguments()
    return args


ROLLING_SRT = (
    "1\n00:00:00,080 --> 00:00:02,070\n\nIn Texas\n\n"
    "2\n00:00:02,070 --> 00:00:02,080\nIn Texas\n \n\n"
    "3\n00:00:02,080 --> 00:00:05,030\nIn Texas\nCalifornia my Texas\n\n"
)

DEDUPED_SRT = (
    "1\n00:00:00,080 --> 00:00:02,070\nIn Texas\n\n"
    "2\n00:00:02,080 --> 00:00:05,030\nCalifornia my Texas\n"
)


class TestRemoveRepeatedCaptionLines(unittest.TestCase):
    def write_srt(self, srt_text: str) -> str:
        temp_dir = tempfile.mkdtemp()
        srt_path = os.path.join(temp_dir, "clip.en.srt")
        with open(srt_path, "w", encoding="utf-8") as srt_file:
            srt_file.write(srt_text)
        return srt_path

    def read_srt(self, srt_path: str) -> str:
        with open(srt_path, encoding="utf-8") as srt_file:
            return srt_file.read()

    def test_rolling_captions_keep_each_line_once(self) -> None:
        srt_path = self.write_srt(ROLLING_SRT)
        download.remove_repeated_caption_lines(srt_path)
        self.assertEqual(self.read_srt(srt_path), DEDUPED_SRT)

    def test_second_run_leaves_file_unchanged(self) -> None:
        srt_path = self.write_srt(ROLLING_SRT)
        download.remove_repeated_caption_lines(srt_path)
        download.remove_repeated_caption_lines(srt_path)
        self.assertEqual(self.read_srt(srt_path), DEDUPED_SRT)

    def test_subtitle_download_dedupes_requested_srt(self) -> None:
        srt_path = self.write_srt(ROLLING_SRT)
        info = {"requested_subtitles": {"en": {"filepath": srt_path}}}
        run_download("subtitle", "best", "en", info)
        self.assertEqual(self.read_srt(srt_path), DEDUPED_SRT)


class TestParseArguments(unittest.TestCase):
    def test_flags_set_kinds_quality_lang(self) -> None:
        argv = ["download.py", "URL", "--kind", "audio", "--quality", "720p", "--lang", "de"]
        args = parse_command_line(argv)
        self.assertEqual(args.url, "URL")
        self.assertEqual(args.kinds, ["audio"])
        self.assertEqual(args.quality, "720p")
        self.assertEqual(args.lang, "de")

    def test_kind_takes_several_values(self) -> None:
        argv = ["download.py", "URL", "--kind", "video", "subtitle"]
        args = parse_command_line(argv)
        self.assertEqual(args.kinds, ["video", "subtitle"])

    def test_missing_url_is_none(self) -> None:
        args = parse_command_line(["download.py"])
        self.assertIsNone(args.url)
        self.assertEqual(args.kinds, ["video"])
        self.assertEqual(args.quality, "best")
        self.assertEqual(args.lang, "en")


class TestPromptChoice(unittest.TestCase):
    def test_empty_answer_returns_default(self) -> None:
        fake_input = mock.MagicMock(side_effect=[""])
        with mock.patch("builtins.input", fake_input):
            answer = download.prompt_choice("Quality", download.QUALITIES, "720p")
        self.assertEqual(answer, "720p")

    def test_invalid_answer_asks_again(self) -> None:
        fake_input = mock.MagicMock(side_effect=["4k", "480p"])
        with mock.patch("builtins.input", fake_input), mock.patch("builtins.print"):
            answer = download.prompt_choice("Quality", download.QUALITIES, "best")
        self.assertEqual(answer, "480p")
        self.assertEqual(fake_input.call_count, 2)


class TestPromptYesNo(unittest.TestCase):
    def test_empty_answer_returns_default(self) -> None:
        fake_input = mock.MagicMock(side_effect=[""])
        with mock.patch("builtins.input", fake_input):
            answer = download.prompt_yes_no("Download Video?", False)
        self.assertIs(answer, False)

    def test_invalid_answer_asks_again(self) -> None:
        fake_input = mock.MagicMock(side_effect=["maybe", "Y"])
        with mock.patch("builtins.input", fake_input), mock.patch("builtins.print"):
            answer = download.prompt_yes_no("Download Video?", False)
        self.assertTrue(answer)
        self.assertEqual(fake_input.call_count, 2)


class TestPromptOptions(unittest.TestCase):
    def test_answers_fill_every_option(self) -> None:
        answers = ["URL", "y", "y", "y", "y", "720p", "fr", "OUT", "firefox", "00:01-00:02"]
        fake_input = mock.MagicMock(side_effect=answers)
        start_args = make_args(None, ["video"])
        with mock.patch("builtins.input", fake_input):
            args = download.prompt_options(start_args)
        self.assertEqual(args.url, "URL")
        self.assertEqual(args.kinds, ["video", "audio", "subtitle", "metadata"])
        self.assertEqual(args.quality, "720p")
        self.assertEqual(args.lang, "fr")
        self.assertEqual(args.output, "OUT")
        self.assertEqual(args.browser, "firefox")
        self.assertEqual(args.time, "00:01-00:02")

    def test_four_no_answers_skip_other_prompts(self) -> None:
        fake_input = mock.MagicMock(side_effect=["URL", "n", "n", "n", "n"])
        start_args = make_args(None, ["video"])
        with mock.patch("builtins.input", fake_input):
            args = download.prompt_options(start_args)
        self.assertEqual(args.kinds, [])
        self.assertEqual(fake_input.call_count, 5)

    def test_csv_path_skips_output_prompt(self) -> None:
        answers = ["list.csv", "n", "n", "y", "n", "fr", "30", "", "none", ""]
        fake_input = mock.MagicMock(side_effect=answers)
        start_args = make_args(None, ["video"])
        with mock.patch("builtins.input", fake_input):
            args = download.prompt_options(start_args)
        self.assertEqual(args.output, ".")
        self.assertEqual(args.lang, "fr")
        self.assertEqual(args.sleep, 30)
        self.assertIsNone(args.rows)
        self.assertEqual(fake_input.call_count, 10)

    def test_csv_path_asks_first_row_and_row_count(self) -> None:
        answers = ["list.csv", "n", "n", "y", "n", "fr", "30", "5", "8", "none", ""]
        fake_input = mock.MagicMock(side_effect=answers)
        start_args = make_args(None, ["video"])
        with mock.patch("builtins.input", fake_input):
            args = download.prompt_options(start_args)
        self.assertEqual(args.rows, [5, 8])
        self.assertEqual(fake_input.call_count, 11)


class TestMain(unittest.TestCase):
    def run_main(self, parsed_args: argparse.Namespace, prompted_args: argparse.Namespace) -> dict:
        fakes = {
            "parse_arguments": mock.MagicMock(return_value=parsed_args),
            "prompt_options": mock.MagicMock(return_value=prompted_args),
            "download": mock.MagicMock(return_value="OUT/VIDEO/clip.mp4"),
            "extract_audio": mock.MagicMock(),
        }
        fake_print = mock.MagicMock()
        fake_sleep = mock.MagicMock()
        with mock.patch.multiple(download, **fakes), mock.patch("builtins.print", fake_print), \
                mock.patch.object(download.time, "sleep", fake_sleep):
            download.main()
        fakes["print"] = fake_print
        fakes["sleep"] = fake_sleep
        return fakes

    def test_missing_url_calls_prompt_options(self) -> None:
        parsed_args = make_args(None, ["video"])
        prompted_args = make_args("URL", ["video"])
        fakes = self.run_main(parsed_args, prompted_args)
        fakes["prompt_options"].assert_called_once_with(parsed_args)
        fakes["download"].assert_called_once_with("URL", ".", "video", "best", None, None, "en")

    def test_each_kind_calls_download(self) -> None:
        parsed_args = make_args("URL", ["video", "subtitle"])
        fakes = self.run_main(parsed_args, parsed_args)
        fakes["prompt_options"].assert_not_called()
        download_calls = fakes["download"].call_args_list
        self.assertEqual(download_calls[0].args[2], "video")
        self.assertEqual(download_calls[1].args[2], "subtitle")
        self.assertEqual(fakes["download"].call_count, 2)

    def test_no_kinds_skips_download(self) -> None:
        parsed_args = make_args("URL", [])
        fakes = self.run_main(parsed_args, parsed_args)
        fakes["download"].assert_not_called()
        fakes["print"].assert_called_once_with("Nothing chosen to download.")

    def test_video_and_audio_download_once_then_extract(self) -> None:
        parsed_args = make_args("URL", ["video", "audio"])
        fakes = self.run_main(parsed_args, parsed_args)
        fakes["download"].assert_called_once_with("URL", ".", "video", "best", None, None, "en")
        fakes["extract_audio"].assert_called_once_with("OUT/VIDEO/clip.mp4")

    def test_csv_path_downloads_each_url_into_title_dir(self) -> None:
        parsed_args = make_args("LIST/list.csv", ["subtitle"])
        fake_read = mock.MagicMock(return_value=["URL1", "URL2"])
        with mock.patch.object(download, "read_csv_urls", fake_read):
            fakes = self.run_main(parsed_args, parsed_args)
        fake_read.assert_called_once_with("LIST/list.csv")
        title_dir = os.path.join("LIST", "VIDEOS", "%(title)s")
        expected_calls = [
            mock.call("URL1", title_dir, "subtitle", "best", None, None, "en"),
            mock.call("URL2", title_dir, "subtitle", "best", None, None, "en"),
        ]
        self.assertEqual(fakes["download"].call_args_list, expected_calls)
        fakes["sleep"].assert_called_once_with(10)

    def test_csv_rows_download_selected_urls(self) -> None:
        parsed_args = make_args("LIST/list.csv", ["subtitle"])
        parsed_args.rows = [2, 1]
        fake_read = mock.MagicMock(return_value=["URL1", "URL2", "URL3"])
        with mock.patch.object(download, "read_csv_urls", fake_read):
            fakes = self.run_main(parsed_args, parsed_args)
        title_dir = os.path.join("LIST", "VIDEOS", "%(title)s")
        fakes["download"].assert_called_once_with("URL2", title_dir, "subtitle", "best", None, None, "en")


class TestExtractAudio(unittest.TestCase):
    def test_writes_mp3_in_audio_dir(self) -> None:
        fake_run = mock.MagicMock()
        with tempfile.TemporaryDirectory() as output_dir:
            video_path = os.path.join(output_dir, "VIDEO", "clip.mp4")
            with mock.patch.object(download.subprocess, "run", fake_run):
                download.extract_audio(video_path)
            audio_dir = os.path.join(output_dir, "AUDIO")
            audio_dir_exists = os.path.isdir(audio_dir)
            expected_path = os.path.join(audio_dir, "clip.mp3")
        self.assertTrue(audio_dir_exists)
        command = fake_run.call_args.args[0]
        self.assertEqual(command[0], "ffmpeg")
        self.assertIn("-vn", command)
        self.assertEqual(command[-1], expected_path)
        self.assertTrue(fake_run.call_args.kwargs["check"])


class TestSelectCsvRows(unittest.TestCase):
    def test_returns_length_rows_from_start(self) -> None:
        urls = ["URL1", "URL2", "URL3", "URL4", "URL5"]
        selected = download.select_csv_rows(urls, 2, 3)
        self.assertEqual(selected, ["URL2", "URL3", "URL4"])

    def test_length_past_last_row_stops_at_last_row(self) -> None:
        urls = ["URL1", "URL2", "URL3"]
        selected = download.select_csv_rows(urls, 3, 5)
        self.assertEqual(selected, ["URL3"])


class TestReadCsvUrls(unittest.TestCase):
    def test_reads_url_column_in_row_order_and_skips_rows_without_url(self) -> None:
        with tempfile.TemporaryDirectory() as csv_dir:
            csv_path = os.path.join(csv_dir, "list.csv")
            with open(csv_path, "w", encoding="utf-8") as csv_file:
                csv_file.write("tab,title,url\n")
                csv_file.write("videos,One,https://example.com/1\n")
                csv_file.write("videos,Blank,\n")
                csv_file.write("videos,Note,see below\n")
                csv_file.write("videos\n")
                csv_file.write("videos,Two,https://example.com/2\n")
            urls = download.read_csv_urls(csv_path)
        self.assertEqual(urls, ["https://example.com/1", "https://example.com/2"])


class TestSaveBrowserCookies(unittest.TestCase):
    def test_extracts_once_and_saves_to_temp_file(self) -> None:
        fake_jar = mock.MagicMock()
        fake_extract = mock.MagicMock(return_value=fake_jar)
        with mock.patch.object(download.yt_dlp.cookies, "extract_cookies_from_browser", fake_extract):
            cookie_file = download.save_browser_cookies("firefox")
        file_exists = os.path.isfile(cookie_file)
        os.remove(cookie_file)
        fake_extract.assert_called_once_with("firefox")
        fake_jar.save.assert_called_once_with(cookie_file)
        self.assertTrue(file_exists)


if __name__ == "__main__":
    unittest.main()
