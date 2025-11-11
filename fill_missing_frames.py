#!/usr/bin/env python3

# Fill in missing frames per roll by synthesizing thumbnail rows so downstream
# downloads/videos have contiguous numbers
# Unsure if missing rows from a downloaded CSV are from search radius or other reasons


import argparse
import csv
from collections import OrderedDict, defaultdict
from pathlib import Path
from urllib.parse import urlparse

START_FRAME = 1

FIELD_ALIASES = {
    "roll": ["Roll (Frame Series)", "Roll"],
    "frame": ["Frame Number", "Frame"],
    "thumbnail": ["Image Link (Thumbnail)", "Thumbnail Image"],
    "date": ["Date", "Photo Date"],
}


def find_field(fieldnames, key):
    for candidate in FIELD_ALIASES[key]:
        if candidate in fieldnames:
            return candidate
    raise KeyError(f"Could not find a column for {key}. Tried: {FIELD_ALIASES[key]}")


def extract_thumbnail_pattern(thumbnail_url, roll, frame_str):
    # Use one known URL to capture the moving parts for synthetic frames
    try:
        parsed = urlparse(thumbnail_url)
        path_parts = parsed.path.strip("/").split("/")
        if len(path_parts) < 4:
            return None
        base_segment = path_parts[0]  # typically 'thumbs'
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


def find_missing_frames(frame_numbers, start_at=START_FRAME):
    # Extend all the way back to START_FRAME so frame numbering always begins at 1
    ordered = sorted(frame_numbers)
    if not ordered:
        return []
    
    missing = []
    first = ordered[0]
    if first > start_at:
        missing.extend(range(start_at, first))
    
    for current, nxt in zip(ordered, ordered[1:]):
        if nxt - current > 1:
            missing.extend(range(current + 1, nxt))
    
    return missing


def build_synthetic_row(fieldnames, defaults, roll_field, frame_field, date_field,
                        thumbnail_field, roll, frame_str, date_value, synthetic_url):
    # Copy over high-level metadata so inferred rows stay consistent
    row = {field: "" for field in fieldnames}
    for field, value in defaults.items():
        if field in row:
            row[field] = value
    row[roll_field] = roll
    row[frame_field] = frame_str
    if date_field:
        row[date_field] = date_value or ""
    row[thumbnail_field] = synthetic_url
    return row


def process_csv(input_path, output_path):
    with open(input_path, encoding="utf-8") as src:
        reader = csv.DictReader(src)
        fieldnames = reader.fieldnames
        if not fieldnames:
            raise ValueError("Input CSV has no headers")
        
        roll_field = find_field(fieldnames, "roll")
        frame_field = find_field(fieldnames, "frame")
        thumbnail_field = find_field(fieldnames, "thumbnail")
        date_field = find_field(fieldnames, "date")
        
        rolls = OrderedDict()
        for row in reader:
            roll = row.get(roll_field, "").strip()
            if not roll:
                continue
            rolls.setdefault(roll, []).append(row)
    
    filled_rows = []
    generated_counts = {}
    
    for roll, rows in rolls.items():
        entries = []
        frame_numbers = []
        for row in rows:
            frame_str = row.get(frame_field, "").strip()
            try:
                frame_int = int(frame_str)
            except ValueError:
                frame_int = None
            entries.append((frame_int, row))
            if frame_int is not None:
                frame_numbers.append(frame_int)
        
        pattern = None
        for frame_int, row in entries:
            url = row.get(thumbnail_field, "").strip()
            frame_str = row.get(frame_field, "").strip()
            if url and frame_str:
                pattern = extract_thumbnail_pattern(url, roll, frame_str)
                if pattern:
                    break
        
        missing_frames = find_missing_frames(frame_numbers) if frame_numbers else []
        new_entries = []
        if pattern and missing_frames:
            defaults = {
                "Media": rows[0].get("Media", ""),
                "Operation Tag": rows[0].get("Operation Tag", ""),
                "BCGS Mapsheet": rows[0].get("BCGS Mapsheet", ""),
                "NTS Mapsheet": rows[0].get("NTS Mapsheet", ""),
                "Scale": rows[0].get("Scale", ""),
                "Focal Length (mm)": rows[0].get("Focal Length (mm)", ""),
            }
            date_default = rows[0].get(date_field, "") if date_field else ""
            
            base_url = pattern["base_url"].rstrip("/")
            year = pattern["year"].strip("/")
            suffix = pattern["suffix"].lstrip("/")
            prefix = "/".join([base_url, year, roll])
            
            for missing in missing_frames:
                synthetic_url = f"{prefix}/{roll}_{missing}_{suffix}"
                new_row = build_synthetic_row(
                    fieldnames,
                    defaults,
                    roll_field,
                    frame_field,
                    date_field,
                    thumbnail_field,
                    roll,
                    str(missing),
                    date_default,
                    synthetic_url,
                )
                new_entries.append((missing, new_row))
            
            generated_counts[roll] = len(new_entries)
        
        combined = entries + new_entries
        combined.sort(
            key=lambda item: (
                item[0] is None,
                item[0] if item[0] is not None else float("inf"),
            )
        )
        filled_rows.extend(row for _, row in combined)
    
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as dst:
        writer = csv.DictWriter(dst, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(filled_rows)
    
    total_generated = sum(generated_counts.values())
    print(f"Wrote filled CSV to {output_path}")
    if total_generated:
        print(f"Generated {total_generated} inferred rows across {len(generated_counts)} rolls.")
    else:
        print("No gaps detected; output matches input.")


def main():
    parser = argparse.ArgumentParser(description="Fill missing roll frames in the CSV.")
    parser.add_argument("input_csv", help="Original CSV exported from BC Open Maps")
    parser.add_argument(
        "output_csv",
        nargs="?",
        help="Destination CSV (default: <input>_filled.csv)"
    )
    args = parser.parse_args()
    
    input_path = Path(args.input_csv)
    if not input_path.exists():
        raise SystemExit(f"Input CSV not found: {input_path}")
    
    output_path = Path(args.output_csv) if args.output_csv else input_path.with_name(f"{input_path.stem}_filled.csv")
    
    process_csv(input_path, output_path)


if __name__ == "__main__":
    main()
