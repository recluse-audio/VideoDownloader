#!/usr/bin/env python3
import argparse
import csv
import datetime
import os
import sys
import urllib.parse
import yt_dlp

from download import prompt_yes_no

DEFAULT_CHANNEL_URL = "https://www.youtube.com/@restishistorypod"
TABS = ["videos", "shorts", "streams"]
CSV_COLUMNS = ["tab", "title", "url", "duration", "upload_date", "availability"]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a CSV spreadsheet of a YouTube channel.")
    parser.add_argument(
        "-o", "--output", default=".", metavar="DIR", help="Output directory (default: current directory)"
    )
    return parser.parse_args()


def prompt_max_count() -> int | None:
    while True:
        answer = input("Max videos per tab (empty for all): ")
        answer = answer.strip()
        if answer == "":
            return None
        if answer.isdigit() and int(answer) > 0:
            return int(answer)
        print("Enter a whole number above 0")


def prompt_date(label: str) -> str | None:
    while True:
        answer = input(f"{label} YYYYMMDD (empty for no limit): ")
        answer = answer.strip()
        if answer == "":
            return None
        if len(answer) == 8 and answer.isdigit():
            return answer
        print("Enter a date as YYYYMMDD")


def prompt_channel_options(args: argparse.Namespace) -> argparse.Namespace:
    url = input(f"Channel URL (empty for {DEFAULT_CHANNEL_URL}): ")
    url = url.strip()
    if url == "":
        url = DEFAULT_CHANNEL_URL
    args.url = url

    tabs = []
    for tab in TABS:
        question = f"List {tab} tab?"
        if prompt_yes_no(question, True):
            tabs.append(tab)
    args.tabs = tabs

    args.max_count = prompt_max_count()
    args.after = prompt_date("Uploaded on or after")
    args.before = prompt_date("Uploaded on or before")
    return args


def strip_tab_suffix(channel_url: str) -> str:
    base_url = channel_url.rstrip("/")
    for tab in TABS:
        tab_suffix = "/" + tab
        if base_url.endswith(tab_suffix):
            base_url = base_url[:-len(tab_suffix)]
    return base_url


# last URL path segment, @handle or the UC id after /channel/
def read_channel_label(channel_url: str) -> str:
    base_url = strip_tab_suffix(channel_url)
    parsed = urllib.parse.urlparse(base_url)
    segments = parsed.path.split("/")
    return segments[-1]


def build_tab_urls(channel_url: str, tabs: list[str]) -> dict[str, str]:
    base_url = strip_tab_suffix(channel_url)
    tab_urls = {}
    for tab in tabs:
        tab_urls[tab] = f"{base_url}/{tab}"
    return tab_urls


def list_tab_entries(tab_url: str, max_count: int | None) -> list[dict]:
    ydl_opts = {
        "extract_flat": "in_playlist",
        "quiet": True,
        "extractor_args": {"youtubetab": {"approximate_date": ["true"]}},
    }
    if max_count is not None:
        ydl_opts["playlistend"] = max_count

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(tab_url, download=False)

    entries = info.get("entries", [])
    return list(entries)


def read_upload_date(entry: dict) -> str:
    timestamp = entry.get("timestamp")
    if timestamp is None:
        return ""
    moment = datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc)
    return moment.strftime("%Y%m%d")


def filter_by_date(entries: list[dict], after: str | None, before: str | None) -> list[dict]:
    kept = []
    for entry in entries:
        upload_date = read_upload_date(entry)
        if upload_date == "":
            kept.append(entry)
            continue
        if after is not None and upload_date < after:
            continue
        if before is not None and upload_date > before:
            continue
        kept.append(entry)
    return kept


def build_rows(tab: str, entries: list[dict]) -> list[dict]:
    rows = []
    for entry in entries:
        upload_date = read_upload_date(entry)
        row = {
            "tab": tab,
            "title": entry.get("title"),
            "url": entry.get("url"),
            "duration": entry.get("duration"),
            "upload_date": upload_date,
            "availability": entry.get("availability"),
        }
        rows.append(row)
    return rows


def write_csv(rows: list[dict], csv_path: str) -> None:
    csv_dir = os.path.dirname(csv_path)
    os.makedirs(csv_dir, exist_ok=True)
    with open(csv_path, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    args = parse_arguments()
    args = prompt_channel_options(args)

    if len(args.tabs) == 0:
        print("No tab chosen to list.")
        return

    tab_urls = build_tab_urls(args.url, args.tabs)
    rows = []
    for tab in args.tabs:
        tab_url = tab_urls[tab]
        try:
            entries = list_tab_entries(tab_url, args.max_count)
        except yt_dlp.utils.DownloadError as e:
            print(f"Skipping {tab}: {e}", file=sys.stderr)
            continue
        kept = filter_by_date(entries, args.after, args.before)
        tab_rows = build_rows(tab, kept)
        rows.extend(tab_rows)

    label = read_channel_label(args.url)
    csv_name = label + ".csv"
    csv_path = os.path.join(args.output, "CHANNELS", label, csv_name)
    write_csv(rows, csv_path)
    row_count = len(rows)
    print(f"Wrote {row_count} rows to {csv_path}")


if __name__ == "__main__":
    main()
