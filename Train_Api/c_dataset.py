
# dataset.py

import os
from typing import Tuple, Optional

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset
from torchvision import transforms

from b_utils import normalize_label

class VideoDataset(Dataset):
    """
    Loads pre-cached, resized video frames saved as .npy files.
    
    This dataset is designed for speed. It assumes you have already run the
    `preprocess_data.py` script to extract and cache frames.
    
    Attributes:
        df (pd.DataFrame): The dataframe containing video paths and labels.
        cache_dir (str): The root directory where cached frames are stored.
        path_col (str): The name of the column in `df` with video paths.
        label_col (str): The name of the column in `df` with labels.
        transform (transforms.Compose): The transformations to apply to the sequence.
    """
    def __init__(
        self,
        df: pd.DataFrame,
        cache_dir: str,
        path_col: str,
        label_col: str,
        transform: Optional[transforms.Compose] = None,
    ):
        self.df = df.reset_index(drop=True)
        self.cache_dir = cache_dir
        self.path_col = path_col
        self.label_col = label_col
        self.transform = transform

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int]:
        """
        Retrieves a single sequence of cached frames and its label.
        
        Returns:
            A tuple containing:
            - A tensor of video frames with shape [S, C, H, W].
            - An integer label (0 for 'real', 1 for 'fake').
        """
        row = self.df.iloc[idx]
        
        # 1. Get label and construct cache path
        label = normalize_label(row[self.label_col])
        video_relative_path = row[self.path_col]
        cache_subfolder_name = os.path.splitext(video_relative_path.replace("/", os.sep).replace("\\", os.sep))[0].replace(os.sep, '_')
        video_cache_path = os.path.join(self.cache_dir, cache_subfolder_name)
        
        # 2. Load the sequence of .npy frames
        frames = []
        num_frames = len(os.listdir(video_cache_path))
        
        for i in range(num_frames):
            frame_path = os.path.join(video_cache_path, f"frame_{i:03d}.npy")
            try:
                frame = np.load(frame_path)
                frames.append(frame)
            except FileNotFoundError:
                # This should not happen if preprocessing was successful
                print(f"Warning: Frame not found {frame_path}. Skipping.")
                continue

        # If loading failed for some reason, return a dummy tensor
        if not frames:
             raise RuntimeError(f"Could not load any frames for video: {video_cache_path}")

        # 3. Stack frames into a single NumPy array [S, H, W, C]
        frames_np = np.stack(frames, axis=0)

        # 4. Apply transformations
        if self.transform:
            frames_tensor = self.transform(frames_np)
        else:
            # Default transform if none provided
            frames_tensor = torch.from_numpy(frames_np).permute(0, 3, 1, 2).float() / 255.0

        return frames_tensor, label


# !! NEW !!: Custom transform class to handle a sequence of frames (as a NumPy array)
class ToTensorVideo(object):
    """Converts a numpy array of [S, H, W, C] to a torch tensor of [S, C, H, W]."""
    def __call__(self, video_np):
        # HWC to CHW and scale to [0, 1]
        return torch.from_numpy(video_np).permute(0, 3, 1, 2).float() / 255.0

# The collate function remains the same as before
def video_collate_fn(batch):
    batch = [item for item in batch if item is not None]
    if not batch: return torch.tensor([]), torch.tensor([])
    xs, ys = zip(*batch)
    x = torch.stack(xs, dim=0)
    y = torch.tensor(ys, dtype=torch.long)
    return x, y