import os
import random
import shutil
import pandas as pd
from pathlib import Path

# # ---------- CONFIGURE YOUR PATHS ----------
# ROOT = r"D:\Major_Project\Train3\Deepfake_Data"  # change if needed; this will hold the new dataset
# SRC_CELEB = r"D:\Major_Project\DeepFake_Video\Celeb_DF(v2)_Dataset"
# SRC_FFPP = r"D:\Major_Project\DeepFake_Video\FaceForensics++_C23"


# ---------------- CONFIGURE YOUR PATHS ----------------
# Adjust these according to your system
SRC_CELEB = r"D:\Major_Project\DeepFake_Video\Celeb_DF(v2)_Dataset"
SRC_FFPP = r"D:\Major_Project\DeepFake_Video\FaceForensics++_C23"
TARGET_ROOT = r"D:\Major_Project\Train3\Deepfake_Data"

# Output dataset structure
TARGET = Path(TARGET_ROOT) / "Deepfake_Dataset"
REAL_DIR = TARGET / "Real"
FAKE_DIR = TARGET / "Fake"
CSV_PATH = TARGET / "label" / "Global_metadata.csv"

# Make sure target folders exist
os.makedirs(REAL_DIR, exist_ok=True)
os.makedirs(FAKE_DIR, exist_ok=True)
os.makedirs(CSV_PATH.parent, exist_ok=True)

# ---------------- COLLECT REAL VIDEOS ----------------
real_paths = []
real_sources = [
    Path(SRC_CELEB) / "Celeb-real",
    Path(SRC_CELEB) / "YouTube-real",
    Path(SRC_FFPP) / "original",
]

for src in real_sources:
    for file in src.glob("*.mp4"):
        real_paths.append(file)

print(f"✅ Total real videos collected: {len(real_paths)}")

# ---------------- COLLECT FAKE VIDEOS ----------------
fake_folders = [
    Path(SRC_CELEB) / "Celeb-synthesis",
    Path(SRC_FFPP) / "DeepFakeDetection",
    Path(SRC_FFPP) / "Deepfakes",
    Path(SRC_FFPP) / "Face2Face",
    Path(SRC_FFPP) / "FaceShifter",
    Path(SRC_FFPP) / "FaceSwap",
    Path(SRC_FFPP) / "NeuralTextures",
]

fake_collections = {f.name: list(f.glob("*.mp4")) for f in fake_folders}

total_real = len(real_paths)
fake_each = total_real // len(fake_collections)

fake_sampled = []
for name, files in fake_collections.items():
    random.shuffle(files)
    pick = files[:fake_each]
    fake_sampled.extend([(name, f) for f in pick])
    print(f"Selected {len(pick)} fake videos from {name}")

print(f"✅ Total fake videos selected: {len(fake_sampled)}")

# ---------------- COPY FILES ----------------
def copy_files(file_list, dest_dir, prefix=None):
    copied = 0
    for item in file_list:
        # Handle tuple (prefix, path)
        if isinstance(item, tuple):
            prefix, src_file = item
        else:
            src_file = item
        new_name = f"{prefix}_{src_file.name}" if prefix else src_file.name
        dest = dest_dir / new_name
        if not dest.exists():
            shutil.copy2(src_file, dest)
            copied += 1
    return copied

print("📦 Copying real videos...")
copy_files(real_paths, REAL_DIR, prefix="real")

print("📦 Copying fake videos...")
copy_files(fake_sampled, FAKE_DIR)

# ---------------- CREATE CSV ----------------
rows = []
for f in REAL_DIR.glob("*.mp4"):
    rows.append({"path": f"Real/{f.name}", "label": "real"})
for f in FAKE_DIR.glob("*.mp4"):
    rows.append({"path": f"Fake/{f.name}", "label": "fake"})

df = pd.DataFrame(rows)
df.to_csv(CSV_PATH, index=False)

# ---------------- SUMMARY ----------------
num_real = len(list(REAL_DIR.glob("*.mp4")))
num_fake = len(list(FAKE_DIR.glob("*.mp4")))

print("\n✅ Dataset preparation complete!")
print(f"📁 Real videos: {num_real}")
print(f"📁 Fake videos: {num_fake}")
print(f"🧾 Global_metadata.csv: {CSV_PATH}")
print(f"📍 Location: {TARGET}")
