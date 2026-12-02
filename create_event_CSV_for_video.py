#!/usr/bin/env python3
import csv
import glob
import json
import os
import re

from yt_dlp.utils import sanitize_filename

from download import read_srt_cues

CSV_COLUMNS = ["url", "title", "words", "match_count", "ranges"]
DEFAULT_SPAN_SECONDS = 2
COMING_SOON = "Video/Audio event detection not ready, coming soon"


def prompt_videos_dir() -> str:
    while True:
        answer = input("VIDEOS folder path: ")
        answer = answer.strip()
        videos_dir = os.path.expanduser(answer)
        normal_dir = os.path.normpath(videos_dir)
        folder_name = os.path.basename(normal_dir)
        if folder_name == "VIDEOS" and os.path.isdir(normal_dir):
            return normal_dir
        print("Enter the path of a VIDEOS folder")


def prompt_event_type() -> str:
    while True:
        print("Event Type To Detect:")
        print("--------------")
        print("[1] Video [Coming Soon]")
        print("[2] Audio [Coming Soon]")
        print("[3] Caption")
        answer = input("Choice: ")
        answer = answer.strip()
        if answer == "3":
            return "caption"
        if answer in ["1", "2"]:
            print(COMING_SOON)
            continue
        print("Choose 1 or 2 or 3")


def prompt_phrase() -> str:
    phrase = ""
    while phrase == "":
        phrase = input("Enter word or phrase to match: ")
        phrase = phrase.strip()
    return phrase


def prompt_span_seconds(default: int) -> int:
    while True:
        answer = input(f"Seconds added on each side of a match ({default}): ")
        answer = answer.strip()
        if answer == "":
            return default
        if answer.isdigit():
            return int(answer)
        print("Enter a whole number of seconds")


def parse_srt_seconds(timestamp: str) -> float:
    stripped = timestamp.strip()
    clock_text, millis_text = stripped.split(",")
    hours_text, minutes_text, seconds_text = clock_text.split(":")
    whole_seconds = int(hours_text) * 3600 + int(minutes_text) * 60 + int(seconds_text)
    return whole_seconds + int(millis_text) / 1000


def format_clock(seconds: float) -> str:
    whole_seconds = int(seconds)
    hours = whole_seconds // 3600
    minutes = (whole_seconds % 3600) // 60
    remainder = whole_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{remainder:02d}"


def find_cue_index(cue_offsets: list[int], char_offset: int) -> int:
    found_index = 0
    for index, cue_offset in enumerate(cue_offsets):
        if cue_offset <= char_offset:
            found_index = index
    return found_index


def find_phrase_ranges(cues: list[tuple[str, list[str]]], phrase: str, span: int) -> list[tuple[float, float]]:
    cue_starts = []
    cue_ends = []
    cue_offsets = []
    transcript = ""
    for timing, caption_lines in cues:
        start_text, end_text = timing.split("-->")
        cue_start = parse_srt_seconds(start_text)
        cue_end = parse_srt_seconds(end_text)
        cue_starts.append(cue_start)
        cue_ends.append(cue_end)
        cue_offsets.append(len(transcript))
        cue_text = " ".join(caption_lines)
        cue_text = cue_text.lower()
        transcript = transcript + cue_text + " "
    needle = phrase.lower()
    escaped_needle = re.escape(needle)
    pattern = r"\b" + escaped_needle + r"\b"
    matches = re.finditer(pattern, transcript)
    ranges = []
    for match in matches:
        first_cue = find_cue_index(cue_offsets, match.start())
        last_cue = find_cue_index(cue_offsets, match.end() - 1)
        range_start = max(cue_starts[first_cue] - span, 0)
        range_end = cue_ends[last_cue] + span
        ranges.append((range_start, range_end))
    return ranges


def read_channel_urls(videos_dir: str) -> dict[str, str]:
    channel_dir = os.path.dirname(videos_dir)
    channel_handle = os.path.basename(channel_dir)
    channel_csv_path = os.path.join(channel_dir, f"{channel_handle}.csv")
    urls_by_folder_name = {}
    if not os.path.isfile(channel_csv_path):
        return urls_by_folder_name
    with open(channel_csv_path, newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            folder_name = sanitize_filename(row["title"])
            urls_by_folder_name[folder_name] = row["url"]
    return urls_by_folder_name


def read_video_info(video_dir: str, channel_urls: dict[str, str]) -> tuple[str, str]:
    folder_name = os.path.basename(video_dir)
    pattern = os.path.join(video_dir, "METADATA", "*.info.json")
    info_paths = glob.glob(pattern)
    if len(info_paths) == 0:
        channel_url = channel_urls.get(folder_name, "")
        return channel_url, folder_name
    with open(info_paths[0], encoding="utf-8") as info_file:
        info = json.load(info_file)
    url = info.get("webpage_url", "")
    title = info.get("title", folder_name)
    return url, title


def build_event_row(video_dir: str, phrase: str, span: int, channel_urls: dict[str, str]) -> dict | None:
    pattern = os.path.join(video_dir, "SUBTITLE", "*.srt")
    srt_paths = glob.glob(pattern)
    if len(srt_paths) == 0:
        return None
    srt_paths.sort()
    with open(srt_paths[0], encoding="utf-8") as srt_file:
        srt_text = srt_file.read()
    cues = read_srt_cues(srt_text)
    ranges = find_phrase_ranges(cues, phrase, span)
    range_texts = []
    for range_start, range_end in ranges:
        start_clock = format_clock(range_start)
        end_clock = format_clock(range_end)
        range_texts.append(f"{start_clock}-{end_clock}")
    url, title = read_video_info(video_dir, channel_urls)
    joined_ranges = ";".join(range_texts)
    return {"url": url, "title": title, "words": phrase, "match_count": len(ranges), "ranges": joined_ranges}


def name_event_csv(phrase: str) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", phrase)
    safe_name = safe_name.strip("_")
    return f"{safe_name}.csv"


def write_event_csv(csv_path: str, rows: list[dict]) -> None:
    csv_dir = os.path.dirname(csv_path)
    os.makedirs(csv_dir, exist_ok=True)
    with open(csv_path, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def analyze_channel_subtitles(videos_dir: str, phrase: str, span: int) -> list[dict]:
    csv_name = name_event_csv(phrase)
    channel_urls = read_channel_urls(videos_dir)
    rows = []
    entry_names = os.listdir(videos_dir)
    entry_names.sort()
    for entry_name in entry_names:
        video_dir = os.path.join(videos_dir, entry_name)
        if not os.path.isdir(video_dir):
            continue
        row = build_event_row(video_dir, phrase, span, channel_urls)
        if row is None:
            continue
        video_csv_path = os.path.join(video_dir, "SUBTITLE", "EVENTS", csv_name)
        write_event_csv(video_csv_path, [row])
        rows.append(row)
    return rows


def main() -> None:
    videos_dir = prompt_videos_dir()
    prompt_event_type()
    phrase = prompt_phrase()
    span = prompt_span_seconds(DEFAULT_SPAN_SECONDS)
    rows = analyze_channel_subtitles(videos_dir, phrase, span)
    channel_dir = os.path.dirname(videos_dir)
    csv_name = name_event_csv(phrase)
    combined_path = os.path.join(channel_dir, "EVENTS", csv_name)
    write_event_csv(combined_path, rows)
    match_total = 0
    for row in rows:
        match_total += row["match_count"]
    print(f'{match_total} matches to "{phrase}"')
    print(f"Saved {combined_path}")


if __name__ == "__main__":
    main()
