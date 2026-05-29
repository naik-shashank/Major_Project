import os
import random
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import torch
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from torch.utils.data import DataLoader
from torchvision import transforms

import e_config as config
from b_utils import autodetect_columns, count_trainable_parameters, normalize_label, set_seed
from c_dataset import ToTensorVideo, VideoDataset, video_collate_fn
from d_model import ResNeXtLSTM


def _load_model(model_path: str, device: str) -> ResNeXtLSTM:
    model = ResNeXtLSTM(bidirectional=config.BIDIRECTIONAL).to(device)
    checkpoint = torch.load(model_path, map_location=device)

    if isinstance(checkpoint, dict) and "model_state_dict" in checkpoint:
        state_dict = checkpoint["model_state_dict"]
    else:
        state_dict = checkpoint

    cleaned_state_dict = {}
    for key, value in state_dict.items():
        cleaned_state_dict[key[7:] if key.startswith("module.") else key] = value

    model.load_state_dict(cleaned_state_dict)
    model.eval()
    return model


def _evaluate_dataset(model, loader, device):
    y_true = []
    y_pred = []
    video_index = 0

    with torch.no_grad():
        for videos, labels in loader:
            if videos.nelement() == 0:
                continue

            videos = videos.to(device)
            labels = labels.to(device)

            logits = model(videos)
            preds = torch.argmax(logits, dim=1)

            batch_true = labels.cpu().tolist()
            batch_pred = preds.cpu().tolist()

            for true_label, pred_label in zip(batch_true, batch_pred):
                true_name = "FAKE" if true_label == 1 else "REAL"
                pred_name = "FAKE" if pred_label == 1 else "REAL"
                status = "OK" if true_label == pred_label else "MISS"
                print(
                    f"[{video_index + 1:03d}] true={true_name:<4} pred={pred_name:<4} {status}"
                )
                video_index += 1

            y_true.extend(batch_true)
            y_pred.extend(batch_pred)

    accuracy = accuracy_score(y_true, y_pred)
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    f1 = f1_score(y_true, y_pred, zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])

    return {
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "confusion_matrix": cm,
        "num_samples": len(y_true),
    }


def _balanced_sample(df, label_col, real_count=100, fake_count=100, seed=42):
    set_seed(seed)

    labeled = df.copy()
    labeled["_normalized_label"] = labeled[label_col].apply(normalize_label)

    real_df = labeled[labeled["_normalized_label"] == 0]
    fake_df = labeled[labeled["_normalized_label"] == 1]

    if real_df.empty or fake_df.empty:
        raise ValueError("Dataset must contain both real and fake videos.")

    real_n = min(real_count, len(real_df))
    fake_n = min(fake_count, len(fake_df))

    real_sample = real_df.sample(n=real_n, random_state=seed)
    fake_sample = fake_df.sample(n=fake_n, random_state=seed)

    sampled = pd.concat([real_sample, fake_sample], ignore_index=True)
    sampled = sampled.sample(frac=1.0, random_state=seed).reset_index(drop=True)
    return sampled.drop(columns=["_normalized_label"])


def generate_report_details(checkpoint_path, metadata_path, cache_dir=None, output_graph="performance_metrics.png"):
    cache_dir = cache_dir or config.CACHE_DIR
    device = config.DEVICE

    df = pd.read_csv(metadata_path)
    path_col, label_col = autodetect_columns(df)
    total_videos = len(df)
    real_count = int((df[label_col].apply(normalize_label) == 0).sum())
    fake_count = int((df[label_col].apply(normalize_label) == 1).sum())
    sample_df = _balanced_sample(df, label_col, real_count=100, fake_count=100, seed=config.SEED)

    transform = transforms.Compose([
        ToTensorVideo(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    dataset = VideoDataset(sample_df, cache_dir, path_col, label_col, transform)
    loader = DataLoader(
        dataset,
        batch_size=1,
        shuffle=False,
        num_workers=config.NUM_WORKERS,
        pin_memory=(device == "cuda"),
        collate_fn=video_collate_fn,
    )

    model = _load_model(checkpoint_path, device)
    metrics = _evaluate_dataset(model, loader, device)

    trainable_params = count_trainable_parameters(model)

    print("--- 6.0 Results and Discussion Overview ---")
    overview = (
        f"The implemented deepfake detection system utilizes a ResNeXt-50 backbone "
        f"coupled with an LSTM layer to capture spatio-temporal features across "
        f"{metrics['num_samples']} randomly selected video samples from the dataset. "
        f"The evaluation used 100 real and 100 fake videos, with every prediction logged "
        f"as it was generated."
    )
    print(overview)

    print("\n--- 6.1 Experimental Results ---")
    print(f"Total Dataset Size: {total_videos} videos")
    print(f"Real Videos: {real_count}")
    print(f"Fake Videos: {fake_count}")
    print(f"Evaluated Samples: {metrics['num_samples']} (100 real, 100 fake requested)")
    print(f"Accuracy: {metrics['accuracy']:.4f}")
    print(f"Precision: {metrics['precision']:.4f}")
    print(f"Recall: {metrics['recall']:.4f}")
    print(f"F1-Score: {metrics['f1']:.4f}")
    print(f"Trainable Parameters: {trainable_params:,}")

    cm = metrics["confusion_matrix"]
    metrics_df = pd.DataFrame(
        {
            "Metric": ["Accuracy", "Precision", "Recall", "F1-Score"],
            "Value": [metrics["accuracy"], metrics["precision"], metrics["recall"], metrics["f1"]],
        }
    )

    plt.figure(figsize=(9, 6))
    colors = ["#2ecc71", "#3498db", "#9b59b6", "#e74c3c"]
    plt.bar(metrics_df["Metric"], metrics_df["Value"], color=colors)
    plt.title("Final Performance Metrics", fontsize=14)
    plt.ylim(0, 1.0)
    plt.grid(axis="y", linestyle="--", alpha=0.7)
    plt.ylabel("Score")

    for i, v in enumerate(metrics_df["Value"]):
        plt.text(i, v + 0.02, f"{v * 100:.1f}%", ha="center", fontweight="bold")

    plt.tight_layout()
    plt.savefig(output_graph)
    plt.close()

    print(f"\n[Graph Generated: {output_graph}]")
    print("\nConfusion Matrix [[Real->Real, Real->Fake], [Fake->Real, Fake->Fake]]:")
    print(cm)


if __name__ == "__main__":
    MODEL_FILE = r"./checkpoints/best_model.pth"
    METADATA = config.CSV_PATH

    if not os.path.exists(MODEL_FILE):
        raise FileNotFoundError(f"Could not find checkpoint: {MODEL_FILE}")
    if not os.path.exists(METADATA):
        raise FileNotFoundError(f"Could not find metadata CSV: {METADATA}")
    if not Path(config.CACHE_DIR).exists():
        raise FileNotFoundError(
            f"Cache directory not found: {config.CACHE_DIR}. Run preprocess_data.py first."
        )

    generate_report_details(MODEL_FILE, METADATA)
