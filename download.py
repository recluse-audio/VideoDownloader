#!/usr/bin/env python3
"""Download YouTube videos using yt-dlp."""

import argparse
import csv
import glob
import os
import subprocess
import sys
import tempfile
import time
import yt_dlp

KINDS = ["video", "audio", "subtitle", "metadata"]
QUALITIES = ["best", "1080p", "720p", "480p"]
BROWSERS = ["chrome", "edge", "firefox", "brave", "opera", "chromium"]


def _find_ffmpeg() -> str | None:
    """Return ffmpeg bin dir if found in WinGet packages, otherwise None."""
    pattern = os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\ffmpeg.exe"
    )
    matches = glob.glob(pattern)
    if matches:
        bin_dir = os.path.dirname(matches[0])
        if bin_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        return bin_dir
    return None


def download(url: str, output_dir: str, kind: str, quality: str, cookie_file: str | None, time_range: str | None,
             lang: str) -> str | None:
    quality_formats = {
        "best": "bestvideo+bestaudio/best",
        "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]",
        "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]",
    }

    if kind == "subtitle":
        kind_dir = "SUBTITLE"
    elif kind == "audio":
        kind_dir = "AUDIO"
    elif kind == "metadata":
        kind_dir = "METADATA"
    else:
        kind_dir = "VIDEO"

    if kind == "audio":
        format_selector = "bestaudio/best"
    else:
        format_selector = quality_formats[quality]

    ydl_opts = {
        "format": format_selector,
        "outtmpl": f"{output_dir}/{kind_dir}/%(title)s.%(ext)s",
        "merge_output_format": "mp4",
        "js_runtimes": {"node": {}},
        "remote_components": ["ejs:github"],
    }

    ffmpeg_dir = _find_ffmpeg()
    if ffmpeg_dir:
        ydl_opts["ffmpeg_location"] = ffmpeg_dir

    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

    if time_range:
        start_str, end_str = time_range.split("-", 1)
        def _to_seconds(t: str) -> float:
            parts = list(map(float, t.split(":")))
            return sum(p * 60 ** (len(parts) - 1 - i) for i, p in enumerate(parts))
        ydl_opts["download_ranges"] = yt_dlp.utils.download_range_func(
            None, [(_to_seconds(start_str), _to_seconds(end_str))]
        )
        ydl_opts["force_keyframes_at_cuts"] = True

    if kind == "audio":
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]

    if kind == "subtitle":
        ydl_opts["skip_download"] = True
        ydl_opts["writesubtitles"] = True
        ydl_opts["writeautomaticsub"] = True
        ydl_opts["subtitleslangs"] = [lang]
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegSubtitlesConvertor",
                "format": "srt",
                "when": "before_dl",
            }
        ]

    if kind == "metadata":
        ydl_opts["skip_download"] = True
        ydl_opts["writeinfojson"] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    if kind == "subtitle":
        remove_repeated_lines_in_subtitles(info)

    downloads = info.get("requested_downloads", [])
    if len(downloads) == 0:
        return None
    return downloads[0]["filepath"]


def read_srt_cues(srt_text: str) -> list[tuple[str, list[str]]]:
    lines = srt_text.splitlines()
    cues = []
    index = 0
    while index < len(lines):
        line = lines[index]
        is_cue_start = False
        if line.strip().isdigit() and index + 1 < len(lines):
            if "-->" in lines[index + 1]:
                is_cue_start = True
        if is_cue_start:
            timing = lines[index + 1]
            cues.append((timing, []))
            index += 2
            continue
        stripped_line = line.strip()
        if len(cues) > 0 and stripped_line != "":
            cues[-1][1].append(stripped_line)
        index += 1
    return cues


def remove_repeated_caption_lines(srt_path: str) -> None:
    with open(srt_path, encoding="utf-8") as srt_file:
        srt_text = srt_file.read()
    cues = read_srt_cues(srt_text)
    output_lines = []
    previous_lines = []
    cue_number = 0
    for timing, caption_lines in cues:
        new_lines = []
        for caption_line in caption_lines:
            if caption_line not in previous_lines:
                new_lines.append(caption_line)
        previous_lines = caption_lines
        if len(new_lines) == 0:
            continue
        cue_number += 1
        output_lines.append(str(cue_number))
        output_lines.append(timing)
        output_lines.extend(new_lines)
        output_lines.append("")
    with open(srt_path, "w", encoding="utf-8") as srt_file:
        srt_file.write("\n".join(output_lines))


def remove_repeated_lines_in_subtitles(info: dict) -> None:
    requested_subtitles = info.get("requested_subtitles")
    if requested_subtitles is None:
        return
    for subtitle in requested_subtitles.values():
        subtitle_path = subtitle.get("filepath", "")
        if subtitle_path.endswith(".srt") and os.path.exists(subtitle_path):
            remove_repeated_caption_lines(subtitle_path)


def extract_audio(video_path: str) -> None:
    kind_dir = os.path.dirname(video_path)
    title_dir = os.path.dirname(kind_dir)
    audio_dir = os.path.join(title_dir, "AUDIO")
    os.makedirs(audio_dir, exist_ok=True)
    video_name = os.path.basename(video_path)
    stem, _ = os.path.splitext(video_name)
    audio_path = os.path.join(audio_dir, stem + ".mp3")
    command = [
        "ffmpeg", "-hide_banner", "-y",
        "-i", video_path,
        "-vn",
        "-codec:a", "libmp3lame",
        "-b:a", "192k",
        audio_path,
    ]
    subprocess.run(command, check=True)


def save_browser_cookies(browser: str) -> str:
    cookie_jar = yt_dlp.cookies.extract_cookies_from_browser(browser)
    file_descriptor, cookie_file = tempfile.mkstemp(suffix=".txt")
    os.close(file_descriptor)
    cookie_jar.save(cookie_file)
    return cookie_file


def read_csv_urls(csv_path: str) -> list[str]:
    urls = []
    with open(csv_path, newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            url = row["url"]
            if url is None:
                continue
            url = url.strip()
            if not url.startswith("http"):
                continue
            urls.append(url)
    return urls


def select_csv_rows(urls: list[str], start: int, length: int) -> list[str]:
    first_index = start - 1
    end_index = first_index + length
    return urls[first_index:end_index]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download a YouTube video.")
    parser.add_argument(
        "url", nargs="?", default=None, help="YouTube video URL or CSV path with a url column (omit it to answer prompts)"
    )
    parser.add_argument(
        "-o", "--output", default=".", metavar="DIR", help="Output directory (default: current directory)"
    )
    parser.add_argument(
        "-k",
        "--kind",
        dest="kinds",
        nargs="+",
        choices=KINDS,
        default=["video"],
        help="One or more of: video as mp4, audio as mp3, subtitle as srt, metadata as json (default: video)",
    )
    parser.add_argument(
        "-q",
        "--quality",
        choices=QUALITIES,
        default="best",
        help="Video quality (default: best)",
    )
    parser.add_argument(
        "-b",
        "--browser",
        choices=BROWSERS,
        default=None,
        metavar="BROWSER",
        help="Pass cookies from browser to bypass bot detection (e.g. chrome, edge, firefox)",
    )
    parser.add_argument(
        "-t",
        "--time",
        default=None,
        metavar="START-END",
        help="Time range to download, e.g. 00:01:00-00:02:30",
    )
    parser.add_argument(
        "-l",
        "--lang",
        default="en",
        metavar="LANG",
        help="Subtitle language code (default: en)",
    )
    parser.add_argument(
        "-s",
        "--sleep",
        type=int,
        default=10,
        metavar="SECONDS",
        help="Seconds to wait between CSV URLs (default: 10)",
    )
    parser.add_argument(
        "-r",
        "--rows",
        nargs=2,
        type=int,
        default=None,
        metavar=("START", "LENGTH"),
        help="CSV URL rows to download from row START counted from 1 for LENGTH rows (default: every row)",
    )
    args = parser.parse_args()
    if args.rows is not None:
        if args.rows[0] < 1 or args.rows[1] < 1:
            parser.error("--rows START and LENGTH must be 1 or more")
    return args


def prompt_choice(label: str, choices: list[str], default: str) -> str:
    choice_list = "/".join(choices)
    while True:
        answer = input(f"{label} [{choice_list}] ({default}): ")
        answer = answer.strip()
        if answer == "":
            return default
        if answer in choices:
            return answer
        print(f"Choose one of: {choice_list}")


def prompt_sleep_seconds(default: int) -> int:
    while True:
        answer = input(f"Seconds between CSV URLs ({default}): ")
        answer = answer.strip()
        if answer == "":
            return default
        if answer.isdigit():
            return int(answer)
        print("Enter a whole number of seconds")


def prompt_csv_rows() -> list[int] | None:
    while True:
        start = input("First CSV row (empty for every row): ")
        start = start.strip()
        if start == "":
            return None
        if start.isdigit() and int(start) >= 1:
            break
        print("Enter a row number of 1 or more")
    while True:
        length = input("Row count: ")
        length = length.strip()
        if length.isdigit() and int(length) >= 1:
            break
        print("Enter a row count of 1 or more")
    return [int(start), int(length)]


def prompt_yes_no(question: str, default: bool) -> bool:
    if default:
        hint = "Y/n"
    else:
        hint = "y/N"
    while True:
        answer = input(f"{question} [{hint}]: ")
        answer = answer.strip()
        answer = answer.lower()
        if answer == "":
            return default
        if answer in ["y", "yes"]:
            return True
        if answer in ["n", "no"]:
            return False
        print("Answer y or n")


def prompt_options(args: argparse.Namespace) -> argparse.Namespace:
    url = ""
    while url == "":
        url = input("URL or CSV path: ")
        url = url.strip()
    args.url = url

    kinds = []
    if prompt_yes_no("Download Video?", True):
        kinds.append("video")
    if prompt_yes_no("Download Separated Audio?", True):
        kinds.append("audio")
    if prompt_yes_no("Download Subtitles?", True):
        kinds.append("subtitle")
    if prompt_yes_no("Download Metadata?", True):
        kinds.append("metadata")
    args.kinds = kinds
    if len(args.kinds) == 0:
        return args

    if "video" in args.kinds:
        args.quality = prompt_choice("Quality", QUALITIES, args.quality)

    if "subtitle" in args.kinds:
        lang = input(f"Subtitle language ({args.lang}): ")
        lang = lang.strip()
        if lang != "":
            args.lang = lang

    if not args.url.lower().endswith(".csv"):
        output = input(f"Output directory ({args.output}): ")
        output = output.strip()
        if output != "":
            args.output = output
    else:
        args.sleep = prompt_sleep_seconds(args.sleep)
        args.rows = prompt_csv_rows()

    browser_choices = ["none"] + BROWSERS
    browser_default = "none"
    if args.browser is not None:
        browser_default = args.browser
    browser = prompt_choice("Cookies from browser", browser_choices, browser_default)
    if browser == "none":
        args.browser = None
    else:
        args.browser = browser

    time_range = input("Time range START-END (empty for the whole video): ")
    time_range = time_range.strip()
    if time_range != "":
        args.time = time_range

    return args


def main() -> None:
    args = parse_arguments()
    if args.url is None:
        args = prompt_options(args)

    if len(args.kinds) == 0:
        print("Nothing chosen to download.")
        return

    if args.url.lower().endswith(".csv"):
        csv_path = os.path.expanduser(args.url)
        csv_dir = os.path.dirname(csv_path)
        output_dir = os.path.join(csv_dir, "VIDEOS", "%(title)s")
        urls = read_csv_urls(csv_path)
        if args.rows is not None:
            urls = select_csv_rows(urls, args.rows[0], args.rows[1])
    else:
        output_dir = args.output
        urls = [args.url]

    audio_from_video = "video" in args.kinds and "audio" in args.kinds

    cookie_file = None
    if args.browser is not None:
        cookie_file = save_browser_cookies(args.browser)

    failed_count = 0
    for index, url in enumerate(urls):
        if index > 0:
            time.sleep(args.sleep)
        try:
            for kind in args.kinds:
                if kind == "audio" and audio_from_video:
                    continue
                downloaded_path = download(url, output_dir, kind, args.quality, cookie_file, args.time, args.lang)
                if kind == "video" and audio_from_video:
                    extract_audio(downloaded_path)
        except yt_dlp.utils.DownloadError as e:
            print(f"Error: {url}: {e}", file=sys.stderr)
            failed_count += 1
        except subprocess.CalledProcessError as e:
            print(f"Error: {url}: ffmpeg exited with code {e.returncode}", file=sys.stderr)
            failed_count += 1

    if cookie_file is not None:
        os.remove(cookie_file)

    if failed_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
