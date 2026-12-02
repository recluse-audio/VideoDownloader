# VIDEO_DOWNLOAD project rules

- `download.py` and `create_channel_video_url_CSV.py` and `create_event_CSV_for_video.py` are the scripts in this repo
- `download.py` and `create_channel_video_url_CSV.py` call the `yt_dlp` Python library
- `create_channel_video_url_CSV.py` imports `prompt_yes_no()` from `download.py`
- `create_event_CSV_for_video.py` imports `read_srt_cues()` from `download.py`
- `yt_dlp` is installed in `venv/` from `requirements.txt` by the `CMD.org` block `create_venv`
- `CMD.org` blocks run `venv/bin/python3`
- `download.py` needs `ffmpeg` and `node` on `PATH`
- Each `#+OUTPUT:` line in `CMD.org` names where that block writes
- Read `#+OUTPUT:` lines and `download.py` for output paths
- `.gitignore` lists `OUTPUT/`
- Run commands live in `CMD.org` in the format `rd_cmd` parses
- Planned work lives under `.claude/PLANS/` in the `rd_plan` layout
