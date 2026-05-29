

# train.py (Updated with resume functionality)

import os
import time
import argparse #! NEW !#
import pandas as pd
import torch
import torch.nn as nn
from sklearn.model_selection import train_test_split
from torch.utils.data import DataLoader
from torchvision import transforms
from tqdm import tqdm

import e_config as config
from c_dataset import VideoDataset, video_collate_fn, ToTensorVideo
from d_model import ResNeXtLSTM, freeze_backbone
from b_utils import (autodetect_columns, count_trainable_parameters, set_seed,
                   setup_environment)


def train_one_epoch(model, loader, criterion, optimizer, device, scaler):
    """Performs one full training pass over the dataset."""
    model.train()
    running_loss = 0.0
    running_corrects = 0
    total_samples = 0

    pbar = tqdm(loader, desc="Training", leave=False)
    for videos, labels in pbar:
        if videos.nelement() == 0:
            continue

        videos = videos.to(device, non_blocking=True)
        labels = labels.to(device, non_blocking=True)

        optimizer.zero_grad(set_to_none=True)

        if scaler:
            with torch.autocast(device_type=device, dtype=torch.float16):
                logits = model(videos)
                loss = criterion(logits, labels)
            
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
        else:
            logits = model(videos)
            loss = criterion(logits, labels)
            loss.backward()
            optimizer.step()

        preds = torch.argmax(logits, dim=1)
        running_loss += loss.item() * videos.size(0)
        running_corrects += torch.sum(preds == labels.data).item()
        total_samples += videos.size(0)

        pbar.set_postfix({
            "loss": f"{running_loss / total_samples:.4f}",
            "acc": f"{running_corrects / total_samples:.4f}"
        })

    epoch_loss = running_loss / total_samples
    epoch_acc = running_corrects / total_samples
    return epoch_loss, epoch_acc


def evaluate(model, loader, criterion, device):
    """Performs one full evaluation pass on the validation set."""
    model.eval()
    running_loss = 0.0
    running_corrects = 0
    total_samples = 0

    with torch.no_grad():
        pbar = tqdm(loader, desc="Validation", leave=False)
        for videos, labels in pbar:
            if videos.nelement() == 0:
                continue

            videos = videos.to(device, non_blocking=True)
            labels = labels.to(device, non_blocking=True)
            
            logits = model(videos)
            loss = criterion(logits, labels)
            
            preds = torch.argmax(logits, dim=1)
            running_loss += loss.item() * videos.size(0)
            running_corrects += torch.sum(preds == labels.data).item()
            total_samples += videos.size(0)

            pbar.set_postfix({
                "loss": f"{running_loss / total_samples:.4f}",
                "acc": f"{running_corrects / total_samples:.4f}"
            })

    epoch_loss = running_loss / total_samples
    epoch_acc = running_corrects / total_samples
    return epoch_loss, epoch_acc


def main():
    """Main function to run the training pipeline."""
    #! NEW !# Add argument parser for resuming
    parser = argparse.ArgumentParser(description="Train Deepfake Detector")
    parser.add_argument("--resume", type=str, default=None, help="Path to checkpoint to resume training from.")
    args = parser.parse_args()

    # --- Setup ---
    setup_environment()
    set_seed(config.SEED)
    os.makedirs(config.SAVE_DIR, exist_ok=True)
    
    print(f"[info] Using device: {config.DEVICE.upper()}")
    print(f"[info] Sequence length: {config.SEQUENCE_LENGTH} frames")

    # --- Data Loading ---
    df = pd.read_csv(config.CSV_PATH)
    path_col, label_col = autodetect_columns(df)
    print(f"[info] Detected columns -> path: '{path_col}', label: '{label_col}'")
    
    df_train, df_val = train_test_split(df, test_size=config.VAL_SPLIT, random_state=config.SEED, shuffle=True, stratify=df[label_col] if label_col in df else None)
    print(f"[info] Train samples: {len(df_train)} | Val samples: {len(df_val)}")

    # --- Datasets and DataLoaders ---
    train_transforms = transforms.Compose([
        ToTensorVideo(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    train_ds = VideoDataset(df_train, config.CACHE_DIR, path_col, label_col, train_transforms)
    val_ds = VideoDataset(df_val, config.CACHE_DIR, path_col, label_col, train_transforms)

    train_loader = DataLoader(train_ds, batch_size=config.BATCH_SIZE, shuffle=True, num_workers=config.NUM_WORKERS, pin_memory=True, collate_fn=video_collate_fn)
    val_loader = DataLoader(val_ds, batch_size=config.BATCH_SIZE, shuffle=False, num_workers=config.NUM_WORKERS, pin_memory=True, collate_fn=video_collate_fn)

    # --- Model, Optimizer, Loss ---
    model = ResNeXtLSTM(bidirectional=config.BIDIRECTIONAL).to(config.DEVICE)
    if config.FREEZE_CNN:
        freeze_backbone(model, freeze=True)

    if torch.cuda.device_count() > 1:
        print(f"[info] Using {torch.cuda.device_count()} GPUs via DataParallel.")
        model = nn.DataParallel(model)

    print(f"[info] Trainable parameters: {count_trainable_parameters(model):,}")
    
    optimizer = torch.optim.AdamW(filter(lambda p: p.requires_grad, model.parameters()), lr=config.LEARNING_RATE, weight_decay=config.WEIGHT_DECAY)
    criterion = nn.CrossEntropyLoss()
    # scaler = torch.amp.GradScaler(device_type=config.DEVICE) if (config.USE_AMP and config.DEVICE == "cuda") else None #! UPDATED !# (Fixed deprecated warning)
    scaler = torch.amp.GradScaler() if (config.USE_AMP and config.DEVICE == "cuda") else None


    # --- ! NEW !: Checkpoint Loading Logic ---
    start_epoch = 1
    best_val_acc = 0.0
    if args.resume and os.path.exists(args.resume):
        print(f"[*] Resuming training from checkpoint: {args.resume}")
        checkpoint = torch.load(args.resume, map_location=config.DEVICE)
        
        # Load model weights (handle DataParallel wrapper)
        if isinstance(model, nn.DataParallel):
            model.module.load_state_dict(checkpoint['model_state_dict'])
        else:
            model.load_state_dict(checkpoint['model_state_dict'])
            
        # Load optimizer state
        optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        
        # Load metadata
        start_epoch = checkpoint['epoch'] + 1
        best_val_acc = checkpoint.get('val_acc', 0.0) # Use .get for backward compatibility
        
        print(f"[*] Resumed from epoch {checkpoint['epoch']}. Starting next epoch at {start_epoch}.")
        print(f"[*] Best validation accuracy so far: {best_val_acc:.4f}")
    # ----------------------------------------

    best_path = ""

    # --- ! UPDATED !: Training Loop starts from start_epoch ---
    for epoch in range(start_epoch, config.EPOCHS + 1):
        print(f"\n===== Epoch {epoch}/{config.EPOCHS} =====")
        start_time = time.time()
        
        train_loss, train_acc = train_one_epoch(model, train_loader, criterion, optimizer, config.DEVICE, scaler)
        val_loss, val_acc = evaluate(model, val_loader, criterion, config.DEVICE)
        
        elapsed_time = time.time() - start_time
        print(f"[Epoch {epoch}] Time: {elapsed_time:.1f}s | Train Loss: {train_loss:.4f} Acc: {train_acc:.4f} | Val Loss: {val_loss:.4f} Acc: {val_acc:.4f}")

        if val_acc > best_val_acc:
            best_val_acc = val_acc
            best_path = os.path.join(config.SAVE_DIR, "best_model.pth")
            
            torch.save({
                "epoch": epoch,
                "model_state_dict": model.module.state_dict() if isinstance(model, nn.DataParallel) else model.state_dict(),
                "optimizer_state_dict": optimizer.state_dict(),
                "val_acc": best_val_acc
            }, best_path)
            print(f"🎉 New best model saved to {best_path} (val_acc: {best_val_acc:.4f})")

    print("\nTraining complete.")
    print(f"🏆 Best validation accuracy: {best_val_acc:.4f}")
    
    if os.path.exists(best_path):
        acc_token = f"{best_val_acc*100:.0f}"
        repo_style_name = f"model_{acc_token}_acc_{config.SEQUENCE_LENGTH}_frames.pt"
        repo_style_path = os.path.join(config.SAVE_DIR, repo_style_name)
        
        checkpoint = torch.load(best_path, map_location="cpu")
        torch.save(checkpoint["model_state_dict"], repo_style_path)
        print(f"Saved final model weights for inference to: {repo_style_path}")
    else:
        print("No best model was saved.")

if __name__ == "__main__":
    main()