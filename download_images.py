#!/usr/bin/env python3
#
# Download BC WIMSI aerial photo thumbnails organized by roll folders

import argparse
import csv
import os
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

DEFAULT_OUTPUT_DIR = "aerial_photos3"
DEFAULT_WORKERS = min(8, os.cpu_count() or 4)
DEFAULT_THROTTLE = 0.2

# WIMSI CSV exports rename columns between views, so keep alias lists around
FIELD_ALIASES = {
    "roll": ["Roll (Frame Series)", "Roll"],
    "frame": ["Frame Number", "Frame"],
    "thumbnail": ["Image Link (Thumbnail)", "Thumbnail Image"],
    "date": ["Date", "Photo Date"],
}


def resolve_field(row, key, description):
    # CSV headers change between export modes, so scan aliases until one hits
    for header in FIELD_ALIASES[key]:
        if header in row and row[header] is not None:
            return row[header].strip()
    raise KeyError(
        f"Missing expected column for {description}. "
        f"Tried headers: {FIELD_ALIASES[key]}"
    )


def extract_thumbnail_pattern(thumbnail_url, roll, frame_str):
    # Use one known URL to capture the prefix/suffix pieces for synthetic frames
    try:
        parsed = urlparse(thumbnail_url)
        path_parts = parsed.path.strip("/").split("/")
        if len(path_parts) < 4:
            return None
        base_segment = path_parts[0]  # usually 'thumbs'
        base_url = f"{parsed.scheme}://{parsed.netloc}/{base_segment}"
        year = path_parts[1]
        filename = path_parts[-1]
        roll_prefix = f"{roll}_"
        if not filename.startswith(roll_prefix):
            return None
        remainder = filename[len(roll_prefix):]
        frame_prefix = f"{frame_str}_"
        if not remainder.startswith(frame_prefix):
            return None
        suffix = remainder[len(frame_prefix):]
        return {"base_url": base_url, "year": year, "suffix": suffix}
    except Exception:
        return None


def find_missing_frames(frames):
    # Find numbers missing inside the observed min/max range so we can patch gaps
    ordered = sorted(frames)
    missing = []
    for current, nxt in zip(ordered, ordered[1:]):
        if nxt - current > 1:
            missing.extend(range(current + 1, nxt))
    return missing


def download_image(
    roll,
    frame,
    thumbnail_url,
    date,
    output_base,
    downloads_by_roll,
    session=None,
    lock=None,
    synthetic=False,
    generated_rolls=None,
    throttle=DEFAULT_THROTTLE,
    progress=None,
):
    # Centralized download helper so throttling and progress stay consistent
    roll_dir = output_base / roll
    roll_dir.mkdir(exist_ok=True)
    
    date_clean = date.replace('/', '-') if date else "unknown-date"
    filename = f"{frame}_{date_clean}.jpg"
    output_path = roll_dir / filename
    
    if output_path.exists():
        status = "Generated" if synthetic else "Already exists"
        print(f"{status}: {roll}/{filename}")
        return False
    
    action = "Generating" if synthetic else "Downloading"
    client = session or requests
    try:
        print(f"{action} {roll}/{filename}...")
        response = client.get(thumbnail_url, timeout=30)
        response.raise_for_status()
        
        with open(output_path, 'wb') as img_file:
            img_file.write(response.content)
        
        if lock:
            with lock:
                downloads_by_roll[roll] = downloads_by_roll.get(roll, 0) + 1
                if synthetic and generated_rolls is not None:
                    generated_rolls[roll] += 1
        else:
            downloads_by_roll.setdefault(roll, 0)
            downloads_by_roll[roll] += 1
            if synthetic and generated_rolls is not None:
                generated_rolls[roll] += 1
        
        return True
    except Exception as e:
        print(f"Error downloading {roll}/{filename}: {e}")
        return False
    finally:
        if throttle and throttle > 0:
            time.sleep(throttle)
        if progress is not None:
            if lock:
                with lock:
                    progress["completed"] += 1
                    should_log = (
                        progress["completed"] == progress["total"]
                        or progress["completed"] % progress["step"] == 0
                    )
            else:
                progress["completed"] += 1
                should_log = (
                    progress["completed"] == progress["total"]
                    or progress["completed"] % progress["step"] == 0
                )
            if should_log:
                print(
                    f"Progress: {progress['completed']}/{progress['total']} downloads complete"
                )

def download_thumbnails(csv_path, output_dir=DEFAULT_OUTPUT_DIR, max_workers=DEFAULT_WORKERS, throttle=DEFAULT_THROTTLE):
    # Gather all tasks up front including synthetic gaps, then fan out downloads
    
    output_base = Path(output_dir)
    output_base.mkdir(exist_ok=True)
    
    downloads_by_roll = {}
    roll_metadata = {}
    download_tasks = []
    
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            roll = resolve_field(row, "roll", "roll / frame series")
            frame = resolve_field(row, "frame", "frame number")
            thumbnail_url = resolve_field(row, "thumbnail", "thumbnail image URL")
            date = resolve_field(row, "date", "photo date")
            frame_int = None
            try:
                frame_int = int(frame)
            except (TypeError, ValueError):
                pass
            
            metadata = roll_metadata.setdefault(roll, {
                "frames": set(),
                "base_url": None,
                "year": None,
                "suffix": None,
                "default_date": date,
            })
            metadata["default_date"] = metadata["default_date"] or date
            if frame_int is not None:
                metadata["frames"].add(frame_int)
            
            pattern = extract_thumbnail_pattern(thumbnail_url, roll, frame)
            if pattern:
                metadata["base_url"] = metadata["base_url"] or pattern["base_url"]
                metadata["year"] = metadata["year"] or pattern["year"]
                metadata["suffix"] = metadata["suffix"] or pattern["suffix"]
            
            if not thumbnail_url:
                print(f"Skipping {roll}/{frame} - no thumbnail URL")
                continue
            
            download_tasks.append({
                "roll": roll,
                "frame": frame,
                "thumbnail_url": thumbnail_url,
                "date": date,
                "synthetic": False,
            })
    
    generated_rolls = defaultdict(int)
    for roll, info in roll_metadata.items():
        frames = info["frames"]
        if not frames:
            continue
        if not (info["base_url"] and info["year"] and info["suffix"]):
            continue
        
        missing_frames = find_missing_frames(frames)
        if not missing_frames:
            continue
        
        default_date = info["default_date"] or "Unknown Date"
        for missing_frame in missing_frames:
            frame_str = str(missing_frame)
            base_url = info["base_url"].rstrip("/")
            year = info["year"].strip("/")
            suffix = info["suffix"].lstrip("/")
            synthetic_base = "/".join([base_url, year, roll])
            synthetic_url = f"{synthetic_base}/{roll}_{frame_str}_{suffix}"
            
            download_tasks.append({
                "roll": roll,
                "frame": frame_str,
                "thumbnail_url": synthetic_url,
                "date": default_date,
                "synthetic": True,
            })
    
    total_tasks = len(download_tasks)
    if not total_tasks:
        print("No downloads scheduled.")
        return
    
    workers = max(1, max_workers)
    lock = threading.Lock()
    progress = {
        "completed": 0,
        "total": total_tasks,
        "step": max(10, total_tasks // 50 or 1),
    }
    
    session = requests.Session()
    adapter = HTTPAdapter(pool_connections=workers * 2, pool_maxsize=workers * 2)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                download_image,
                roll=task["roll"],
                frame=task["frame"],
                thumbnail_url=task["thumbnail_url"],
                date=task["date"],
                output_base=output_base,
                downloads_by_roll=downloads_by_roll,
                session=session,
                lock=lock,
                synthetic=task["synthetic"],
                generated_rolls=generated_rolls,
                throttle=throttle,
                progress=progress,
            )
            for task in download_tasks
        ]
        
        for future in as_completed(futures):
            future.result()
    
    session.close()
    
    print("\n" + "="*60)
    print("DOWNLOAD SUMMARY")
    print("="*60)
    for roll, count in sorted(downloads_by_roll.items()):
        print(f"{roll}: {count} images")
    total_generated = sum(generated_rolls.values())
    if total_generated:
        print(f"\nGenerated {total_generated} inferred frames across {len([r for r,c in generated_rolls.items() if c])} rolls")
    total_attempts = total_tasks
    total_success = sum(downloads_by_roll.values())
    print(f"\nScheduled downloads: {total_attempts}")
    print(f"Completed downloads: {total_success}")
    print(f"Max workers used: {workers}")
    print(f"Throttle per request: {throttle} seconds")
    print(f"Total rolls with downloads: {len(downloads_by_roll)}")
    print(f"Images saved to: {output_base.absolute()}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download BC WIMSI thumbnail JPGs organized by roll.")
    parser.add_argument("csv_file", help="Input CSV exported from the BC WIMSI search")
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Destination directory for roll folders (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Number of parallel download workers (default: {DEFAULT_WORKERS})",
    )
    parser.add_argument(
        "--throttle",
        type=float,
        default=DEFAULT_THROTTLE,
        help=f"Politeness delay between requests per worker in seconds (default: {DEFAULT_THROTTLE})",
    )
    args = parser.parse_args()
    
    csv_file = Path(args.csv_file)
    if not csv_file.exists():
        raise SystemExit(f"Error: File not found: {csv_file}")
    
    download_thumbnails(
        str(csv_file),
        output_dir=args.output_dir,
        max_workers=args.workers,
        throttle=max(0.0, args.throttle),
    )
