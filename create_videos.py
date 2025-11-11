#!/usr/bin/env python3
# Convert roll folders of JPGs into MP4 flythroughs via ffmpeg

import argparse
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

def natural_sort_key(filename):
    # Frame numbers drive ordering even if the rest of the name changes
    match = re.search(r'^(\d+)', filename)
    if match:
        return int(match.group(1))
    return filename

def create_video_from_folder(
    folder_path,
    fps=1,
    output_dir=None,
    max_width=1280,
    encoder="libx264",
    preset="veryfast",
    crf=20,
    bitrate=None,
):
    # Wrap ffmpeg invocation so every roll renders with the same flags
    folder = Path(folder_path).expanduser().resolve()
    
    if not folder.exists():
        print(f"Error: Folder not found: {folder}")
        return False
    
    jpg_files = sorted([f for f in folder.glob("*.jpg")], key=lambda x: natural_sort_key(x.name))
    
    if not jpg_files:
        print(f"No JPG files found in {folder}")
        return False
    
    print(f"\nProcessing {folder.name}:")
    print(f"  Found {len(jpg_files)} images")
    print(f"  Frame range: {jpg_files[0].name} to {jpg_files[-1].name}")
    
    if output_dir:
        output_dir = Path(output_dir).expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        output_dir = folder.parent
    
    output_video = output_dir / f"{folder.name}.mp4"
    
    filelist_path = folder / "filelist.txt"
    with open(filelist_path, 'w') as f:
        for jpg in jpg_files:
            f.write(f"file '{jpg.name}'\n")
    
    scale_filter = f"scale={max_width}:-2" if max_width else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    ffmpeg_cmd = [
        'ffmpeg',
        '-hide_banner',
        '-loglevel', 'warning',
        '-f', 'concat',
        '-safe', '0',
        '-i', str(filelist_path),
        '-r', str(fps),
        '-vf', scale_filter,
        '-c:v', encoder,
        '-pix_fmt', 'yuv420p', 
        '-movflags', '+faststart',
        '-y',  
    ]
    
    if encoder == "libx264":
        ffmpeg_cmd.extend(['-preset', preset, '-crf', str(crf)])
    elif bitrate:
        ffmpeg_cmd.extend(['-b:v', bitrate])
    
    ffmpeg_cmd.append(str(output_video))
    
    try:
        print(f"  Creating video: {output_video.name}")
        subprocess.run(
            ffmpeg_cmd,
            cwd=folder,
            capture_output=True,
            text=True,
            check=True
        )
        print(f"   Video created successfully")
        
        duration = len(jpg_files) / fps
        print(f"  Duration: {duration:.1f} seconds ({len(jpg_files)} frames @ {fps} fps)")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"   Error creating video:")
        print(f"  {e.stderr}")
        return False
    except Exception as e:
        print(f"   Unexpected error: {e}")
        return False
    finally:
        filelist_path.unlink(missing_ok=True)

def process_all_folders(
    base_dir="aerial_photos",
    fps=1,
    max_width=1280,
    encoder="libx264",
    preset="veryfast",
    crf=20,
    bitrate=None,
    workers=1,
):
    # Handles both single-roll folders and a root directory full of rolls
    
    base_path = Path(base_dir).expanduser().resolve()
    
    if not base_path.exists():
        print(f"Error: Directory not found: {base_dir}")
        print("Run download_thumbnails.py first!")
        return
    
    roll_folders = [d for d in base_path.iterdir() if d.is_dir() and d.name != "videos"]
    
    direct_jpgs = list(base_path.glob("*.jpg"))
    if direct_jpgs and not roll_folders:
        videos_dir = base_path / "videos"
        videos_dir.mkdir(exist_ok=True)
        
        print("="*60)
        print(f"Creating video for single roll folder: {base_path.name}")
        print(f"Frame rate: {fps} fps")
        print("="*60)
        
        success = create_video_from_folder(
            base_path,
            fps=fps,
            output_dir=videos_dir,
            max_width=max_width,
            encoder=encoder,
            preset=preset,
            crf=crf,
            bitrate=bitrate,
        )
        
        print("\n" + "="*60)
        print("SUMMARY")
        print("="*60)
        if success:
            print(f"Successfully created video for {base_path.name}")
        else:
            print(f"Failed to create video for {base_path.name}")
        print(f"Videos saved to: {videos_dir.absolute()}")
        return
    
    videos_dir = base_path / "videos"
    videos_dir.mkdir(exist_ok=True)
    
    if not roll_folders:
        print(f"No roll folders found in {base_dir}")
        return
    
    print("="*60)
    print(f"Creating videos from {len(roll_folders)} roll folders")
    print(f"Frame rate: {fps} fps")
    print(f"Encoder: {encoder} (preset={preset}, crf={crf})")
    print(f"Max width: {max_width if max_width else 'original'}")
    print(f"Parallel workers: {workers}")
    print("="*60)
    
    success_count = 0
    folders = sorted(roll_folders)
    
    if workers <= 1:
        for folder in folders:
            if create_video_from_folder(
                folder,
                fps=fps,
                output_dir=videos_dir,
                max_width=max_width,
                encoder=encoder,
                preset=preset,
                crf=crf,
                bitrate=bitrate,
            ):
                success_count += 1
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    create_video_from_folder,
                    folder,
                    fps,
                    videos_dir,
                    max_width,
                    encoder,
                    preset,
                    crf,
                    bitrate,
                ): folder
                for folder in folders
            }
            for future in as_completed(futures):
                if future.result():
                    success_count += 1
    
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    print(f"Successfully created {success_count}/{len(roll_folders)} videos")
    print(f"Videos saved to: {videos_dir.absolute()}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create MP4 flythroughs for each roll folder.")
    parser.add_argument("base_dir", nargs="?", default="aerial_photos", help="Directory containing roll folders or a single roll")
    parser.add_argument("--fps", type=float, default=1, help="Frames per second")
    parser.add_argument("--max-width", type=int, default=1280, help="Scale output width (pixels). Use 0 to keep original.")
    parser.add_argument("--encoder", default="libx264", help="FFmpeg video encoder (e.g., libx264, h264_videotoolbox)")
    parser.add_argument("--preset", default="veryfast", help="Encoder preset (libx264 only)")
    parser.add_argument("--crf", type=float, default=20, help="Constant Rate Factor (libx264 only)")
    parser.add_argument("--bitrate", default=None, help="Target bitrate (used for hardware encoders)")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent encodes when processing multiple rolls")
    args = parser.parse_args()
    
    print(f"Base directory: {args.base_dir}")
    print(f"FPS: {args.fps}")
    print()
    
    process_all_folders(
        base_dir=args.base_dir,
        fps=args.fps,
        max_width=args.max_width if args.max_width > 0 else None,
        encoder=args.encoder,
        preset=args.preset,
        crf=args.crf,
        bitrate=args.bitrate,
        workers=max(1, args.workers),
    )
