# preprocess_data.py (Parallel Version)

import os
import cv2
import numpy as np
import pandas as pd
from tqdm import tqdm
import multiprocessing
from functools import partial
import concurrent.futures
from tqdm import tqdm


import e_config as config
from b_utils import autodetect_columns, resolve_video_path

def process_single_video(row_tuple, root_dir, cache_dir, seq_len, img_size, path_col):
    """
    Worker function to process one video. It takes a tuple of (index, row_data)
    and performs the caching operation for that single video.
    """
    _, row = row_tuple
    
    # 1. Determine paths
    video_relative_path = row[path_col]
    video_full_path = resolve_video_path(root_dir, video_relative_path)
    
    cache_subfolder_name = os.path.splitext(video_relative_path.replace("/", os.sep).replace("\\", os.sep))[0].replace(os.sep, '_')
    video_cache_path = os.path.join(cache_dir, cache_subfolder_name)
    
    # 2. Check if already processed
    if os.path.exists(video_cache_path) and len(os.listdir(video_cache_path)) >= seq_len:
        return f"Skipped (already cached): {video_relative_path}"

    os.makedirs(video_cache_path, exist_ok=True)

    # 3. Open video and extract frames
    cap = cv2.VideoCapture(video_full_path)
    if not cap.isOpened():
        return f"Failed (could not open): {video_relative_path}"
    
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    if total_frames <= 0:
        cap.release()
        return f"Failed (no frames): {video_relative_path}"

    # 4. Get frame indices
    if total_frames < seq_len:
        indices = np.arange(total_frames).tolist()
        indices.extend(indices * (seq_len // total_frames))
        indices = indices[:seq_len]
    else:
        indices = np.linspace(0, total_frames - 1, num=seq_len, dtype=int).tolist()
    
    # 5. Read, process, and save frames
    for i, frame_idx in enumerate(indices):
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        if not ret:
            if 'prev_frame' in locals():
                frame = prev_frame
            else:
                frame = np.zeros((img_size, img_size, 3), dtype=np.uint8)

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frame_resized = cv2.resize(frame_rgb, (img_size, img_size))
        
        frame_filename = os.path.join(video_cache_path, f"frame_{i:03d}.npy")
        np.save(frame_filename, frame_resized)
        
        prev_frame = frame_resized

    cap.release()
    return f"Success: {video_relative_path}"


def main():
    """
    Main function to run the parallel preprocessing pipeline (Threaded Version).
    """
    print("--- Starting Video Preprocessing and Caching (Threaded Version) ---")

    os.makedirs(config.CACHE_DIR, exist_ok=True)
    df = pd.read_csv(config.CSV_PATH)
    path_col, _ = autodetect_columns(df)

    num_workers = max(2, os.cpu_count() - 1)
    print(f"Found {len(df)} videos to process using {num_workers} threads.")

    # Partial function for constant arguments
    task_func = partial(
        process_single_video,
        root_dir=config.ROOT_DIR,
        cache_dir=config.CACHE_DIR,
        seq_len=config.SEQUENCE_LENGTH,
        img_size=config.IMAGE_SIZE,
        path_col=path_col
    )

    # Thread pool instead of multiprocessing
    with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = [executor.submit(task_func, row) for row in df.iterrows()]
        results = []
        for f in tqdm(concurrent.futures.as_completed(futures), total=len(futures), desc="Preprocessing Videos"):
            results.append(f.result())

    print("\n--- Preprocessing Complete! ---")
    print(f"All frames are cached in: {config.CACHE_DIR}")


if __name__ == "__main__":
    main()