# utils.py

import os
import random
import subprocess
import sys
import shlex
from typing import Tuple, Optional, List

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

def setup_environment():
    """
    Ensures all required packages are installed.
    """
    def _run(cmd: str) -> int:
        print(f"[setup] {cmd}")
        # Use shell=True for Windows compatibility, split for Linux/macOS
        return subprocess.call(cmd, shell=sys.platform == "win32")

    def ensure_package(import_name: str, pip_name: Optional[str] = None, extra_args: str = ""):
        try:
            __import__(import_name)
        except ImportError:
            pip_pkg = pip_name if pip_name else import_name
            print(f"[setup] Package '{import_name}' not found. Installing '{pip_pkg}'...")
            # Prefer GPU wheels in Colab when installing torch/torchvision automatically
            if pip_pkg in ("torch", "torchvision") and 'google.colab' in sys.modules:
                # If this fails, fallback to default pip
                code = _run(f"{sys.executable} -m pip install -U torch torchvision --index-url https://download.pytorch.org/whl/cu121")
                if code != 0:
                    _run(f"{sys.executable} -m pip install -U torch torchvision")
                return
            _run(f"{sys.executable} -m pip install -U {pip_pkg} {extra_args}")

    # Core runtime deps
    ensure_package("torch")
    ensure_package("torchvision")
    ensure_package("tqdm")
    ensure_package("pandas")
    ensure_package("numpy")
    ensure_package("cv2", "opencv-python")
    ensure_package("sklearn", "scikit-learn")
    print("[setup] Environment check complete.")


def set_seed(seed: int = 42):
    """
    Sets the random seed for reproducibility.
    """
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    # Ensure deterministic behavior for cuDNN
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def resolve_video_path(root: str, path_value: str) -> str:
    """
    Resolves the absolute path to a video file.
    """
    if os.path.isabs(path_value) and os.path.exists(path_value):
        return path_value
    
    cand = os.path.join(root, path_value)
    if os.path.exists(cand):
        return cand
        
    if not os.path.isabs(path_value):
        for dirpath, _, filenames in os.walk(root):
            if os.path.basename(path_value) in filenames:
                return os.path.join(dirpath, os.path.basename(path_value))
                
    return path_value # Fallback

def autodetect_columns(df: pd.DataFrame) -> Tuple[str, str]:
    """
    Automatically detects the path and label columns from the dataframe.
    """
    path_cands = ["path", "video", "filepath", "file", "filename", "name"]
    label_cands = ["label", "target", "class", "is_fake", "is_real", "y"]
    path_col = None
    label_col = None

    df_cols = [c.lower() for c in df.columns]
    
    for c in path_cands:
        if c in df_cols:
            path_col = df.columns[df_cols.index(c)]
            break
            
    for c in label_cands:
        if c in df_cols:
            label_col = df.columns[df_cols.index(c)]
            break

    if path_col is None:
        for c in df.columns:
            if df[c].astype(str).str.contains(".mp4", case=False).any():
                path_col = c
                break
    if path_col is None: path_col = df.columns[0]

    if label_col is None:
        for c in df.columns:
            if c == path_col: continue
            vals = df[c].dropna().astype(str).str.lower().unique()
            if any(v in ("0", "1") for v in vals) or any("real" in v for v in vals) or any("fake" in v for v in vals):
                label_col = c
                break
    if label_col is None: label_col = df.columns[1]

    return path_col, label_col


def normalize_label(v) -> int:
    """
    Converts label representations (e.g., "real", "fake", 0, 1) to a binary integer.
    real -> 0, fake -> 1
    """
    if isinstance(v, str):
        lv = v.strip().lower()
        if "real" in lv: return 0
        if "fake" in lv: return 1
        try: return int(float(lv))
        except (ValueError, TypeError): pass
    if isinstance(v, (int, float, np.number)):
        return int(v)
    return 0 # Fallback for unknown formats


def count_trainable_parameters(model: nn.Module) -> int:
    """
    Counts the number of parameters in a model that require gradients.
    """
    return sum(p.numel() for p in model.parameters() if p.requires_grad)