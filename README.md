# bc-airphoto-tools

[BC WIMSI aerial photo](https://www2.gov.bc.ca/gov/content/data/geographic-data-services/digital-imagery/imagery-search) toolkit. Scriptable CSV fetch, frame padding, thumbnail downloader, video flythroughs.

## Requirements
- Python 3.9+
- `requests`
- ffmpeg in `PATH`
- A smile on your face

## Quick start
1. Export the CSV
Use the script below or go to https://a100.gov.bc.ca/pub/wimsi/AirphotoSearch
   ```bash
   python3 fetch_wimsi_csv.py \
     --geographical-name "Some Place" \
     --lat 49.1227777736 \
     --lon -116.2908333338 \
     --secondary-radius 100 \
     --output some_place.csv
   ```
2. Fill missing frame numbers (optional but handy)
   ```bash
   python3 fill_missing_frames.py some_place.csv some_place_filled.csv
   ```
3. Download thumbnails (adjust workers/throttle to personal patience)
   ```bash
   python3 download_images.py some_place_filled.csv \
     --output-dir aerial_photos_some_place \
     --workers 12 \
     --throttle 0.05
   ```
4. Build MP4 flythroughs (these are mostly nausea inducing)
   ```bash
   python3 create_videos.py aerial_photos_some_place \
     --fps 1 \
     --workers 3 \
     --preset veryfast
   ```

## Tools
- `fetch_wimsi_csv.py` – POSTs straight to the BC WIMSI endpoint to retrieve a CSV - be mindful of requesting large CSVs, 100km radius results in a ~7MB CSV
- `fill_missing_frames.py` – inserts inferred frame rows so downloads/videos stay sequential even when the CSV has gaps
- `download_images.py` – parallel thumbnail fetcher with per-roll gap filling
- `create_videos.py` – ffmpeg wrapper that handles a single roll folder or a directory of rolls and supports multiple encoders/presets, uses the aerial photos to make a video
