# # config.py

# import torch

# # -- Project paths --
# # TODO: Adjust these paths to match your local setup.
# # Root directory containing the 'Real' and 'Fake' subfolders.
# ROOT_DIR = r"D:\Major_Project\Train3\Deepfake_Data\Deepfake_Dataset" 
# # Path to the CSV file with labels.
# CSV_PATH = r"D:\Major_Project\Train3\Deepfake_Data\Deepfake_Dataset\label\Global_metadata.csv"
# # Directory to save model checkpoints.
# SAVE_DIR = "./checkpoints"

# # -- Data loading and preprocessing --
# # Number of frames to sample from each video.
# SEQUENCE_LENGTH = 60
# # The height and width to resize each frame to.
# IMAGE_SIZE = 112 
# # Number of CPU workers for the DataLoader.
# NUM_WORKERS = 4 
# # Percentage of data to use for the validation set.
# VAL_SPLIT = 0.1 

# # -- Model architecture --
# # Set to True to use a bidirectional LSTM.
# BIDIRECTIONAL = False
# # Set to True to freeze the weights of the ResNeXt backbone.
# FREEZE_CNN = False 

# # -- Training hyperparameters --
# # Number of training epochs.
# EPOCHS = 10
# # Batch size (reduce if you encounter CUDA out-of-memory errors).
# BATCH_SIZE = 4
# # Learning rate for the AdamW optimizer.
# LEARNING_RATE = 1e-4
# # Weight decay for regularization.
# WEIGHT_DECAY = 1e-4

# # -- Environment and reproducibility --
# # The device to run training on ('cuda' or 'cpu').
# DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
# # Random seed for reproducibility.
# SEED = 42
# # Use Automatic Mixed Precision (AMP) for faster training on NVIDIA GPUs.
# USE_AMP = True




# config.py

import torch

# -- Project paths --
# TODO: Adjust these paths to match your local setup.
# Root directory containing the original 'Real' and 'Fake' video subfolders.
ROOT_DIR = r"D:\Major_Project\Train3\Deepfake_Data\Deepfake_Dataset" 
# Path to the CSV file with labels.
CSV_PATH = r"D:\Major_Project\Train3\Deepfake_Data\Deepfake_Dataset\label\Global_metadata.csv"
# Directory to save model checkpoints.
SAVE_DIR = "./checkpoints"
# !! NEW !!: Directory to store the preprocessed .npy frame files.
CACHE_DIR = "./frame_cache"


# -- Data loading and preprocessing --
SEQUENCE_LENGTH = 60
IMAGE_SIZE = 112 
NUM_WORKERS = 0  # Increased for potentially faster data loading
VAL_SPLIT = 0.1 

# -- Model architecture --
BIDIRECTIONAL = False
FREEZE_CNN = False 

# -- Training hyperparameters --
EPOCHS = 10
# !! UPDATED !!: Increased batch size for faster GPU utilization.
# Adjust this based on your GPU's VRAM. 8, 12, or 16 are good values to try.
BATCH_SIZE = 2
LEARNING_RATE = 1e-4
WEIGHT_DECAY = 1e-4

# -- Environment and reproducibility --
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
SEED = 42
USE_AMP = True