# test.py - Deepfake Video Detection Test Script

import os
import sys
from typing import Tuple

import cv2
import numpy as np
import torch
from torchvision import transforms

# Import project modules
from d_model import ResNeXtLSTM
import e_config as config


class VideoPreprocessor:
    """
    Handles video preprocessing including frame extraction, sampling, and normalization.
    """
    def __init__(self, seq_len: int = 60, img_size: int = 112):
        self.seq_len = seq_len
        self.img_size = img_size
        
        # Define the same transforms used during training
        self.transform = transforms.Compose([
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
    
    def extract_frames(self, video_path: str) -> np.ndarray:
        """
        Extract and sample frames from a video file.
        
        Args:
            video_path: Path to the video file
            
        Returns:
            NumPy array of shape [S, H, W, C] with RGB frames
        """
        cap = cv2.VideoCapture(video_path)
        
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open video file: {video_path}")
        
        try:
            # Get total number of frames
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            
            if total_frames <= 0:
                raise RuntimeError(f"Video has no frames: {video_path}")
            
            # Calculate frame indices to sample uniformly
            if total_frames < self.seq_len:
                # If video is shorter than required sequence, repeat frames
                indices = np.arange(total_frames).tolist()
                indices.extend(indices * (self.seq_len // total_frames))
                indices = indices[:self.seq_len]
            else:
                # Uniformly sample frames across the entire video
                indices = np.linspace(0, total_frames - 1, num=self.seq_len, dtype=int).tolist()
            
            frames = []
            prev_frame = None
            
            for frame_idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                ret, frame = cap.read()
                
                if not ret:
                    # If reading fails, use the previous frame or create a black frame
                    if prev_frame is not None:
                        frame = prev_frame
                    else:
                        frame = np.zeros((self.img_size, self.img_size, 3), dtype=np.uint8)
                
                # Convert BGR (OpenCV default) to RGB
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                
                # Resize frame to required size
                frame_resized = cv2.resize(frame_rgb, (self.img_size, self.img_size))
                
                frames.append(frame_resized)
                prev_frame = frame_resized
            
            # Stack frames into array [S, H, W, C]
            frames_np = np.stack(frames, axis=0)
            
        finally:
            cap.release()
        
        return frames_np
    
    def preprocess(self, frames_np: np.ndarray) -> torch.Tensor:
        """
        Convert NumPy frames to normalized PyTorch tensor.
        
        Args:
            frames_np: NumPy array of shape [S, H, W, C]
            
        Returns:
            PyTorch tensor of shape [S, C, H, W]
        """
        # Convert to tensor and change from [S, H, W, C] to [S, C, H, W]
        frames_tensor = torch.from_numpy(frames_np).permute(0, 3, 1, 2).float() / 255.0
        
        # Apply normalization (ImageNet statistics)
        frames_tensor = self.transform(frames_tensor)
        
        return frames_tensor


class DeepfakeDetector:
    """
    Main class for deepfake detection inference.
    """
    def __init__(self, model_path: str, device: str = None):
        """
        Initialize the detector with a trained model.
        
        Args:
            model_path: Path to the trained model checkpoint (.pth file)
            device: Device to run inference on ('cuda' or 'cpu'). Auto-detects if None.
        """
        self.device = device if device else ('cuda' if torch.cuda.is_available() else 'cpu')
        self.model_path = model_path
        
        # Initialize model
        self.model = ResNeXtLSTM(
            num_classes=2,
            bidirectional=config.BIDIRECTIONAL
        ).to(self.device)
        
        print(f"Loading the Model from: {model_path}.....")
        # Load trained weights
        self._load_model()
        
        # Set model to evaluation mode
        self.model.eval()
        
        # Initialize preprocessor
        self.preprocessor = VideoPreprocessor(
            seq_len=config.SEQUENCE_LENGTH,
            img_size=config.IMAGE_SIZE
        )
        
        print(f"[✓] Model loaded successfully from: {model_path}")
        print(f"[✓] Using device: {self.device.upper()}")
        print(f"[✓] Sequence length: {config.SEQUENCE_LENGTH} frames")
        print(f"[✓] Image size: {config.IMAGE_SIZE}x{config.IMAGE_SIZE}")
    
    def _load_model(self):
        """Load model weights from checkpoint file."""
        if not os.path.exists(self.model_path):
            raise FileNotFoundError(f"Model checkpoint not found at: {self.model_path}")
        
        try:
            checkpoint = torch.load(self.model_path, map_location=self.device)
            
            # Handle different checkpoint formats
            if isinstance(checkpoint, dict):
                if 'model_state_dict' in checkpoint:
                    state_dict = checkpoint['model_state_dict']
                else:
                    state_dict = checkpoint
            else:
                state_dict = checkpoint
            
            # Remove 'module.' prefix if model was trained with DataParallel
            new_state_dict = {}
            for k, v in state_dict.items():
                if k.startswith('module.'):
                    new_state_dict[k[7:]] = v
                else:
                    new_state_dict[k] = v
            
            self.model.load_state_dict(new_state_dict)
            
        except Exception as e:
            raise RuntimeError(f"Failed to load model checkpoint: {str(e)}")
    
    def predict(self, video_path: str, return_confidence: bool = True) -> Tuple[str, float]:
        """
        Predict whether a video is real or fake.
        
        Args:
            video_path: Path to the video file to analyze
            return_confidence: Whether to return confidence score
            
        Returns:
            Tuple of (prediction, confidence) where:
            - prediction is either "REAL" or "FAKE"
            - confidence is a float between 0 and 1
        """
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found: {video_path}")
        
        print(f"\n[→] Processing video: {video_path}")
        
        # Step 1: Extract and preprocess frames
        print("[1/3] Extracting frames...")
        frames_np = self.preprocessor.extract_frames(video_path)
        
        print(f"[2/3] Preprocessing {len(frames_np)} frames...")
        frames_tensor = self.preprocessor.preprocess(frames_np)
        
        # Add batch dimension: [1, S, C, H, W]
        frames_tensor = frames_tensor.unsqueeze(0).to(self.device)
        
        # Step 2: Run inference
        print("[3/3] Running model inference...")
        with torch.no_grad():
            logits = self.model(frames_tensor)  # Shape: [1, 2]
            probabilities = torch.softmax(logits, dim=1)  # Convert to probabilities
            pred_class = torch.argmax(probabilities, dim=1).item()
            confidence = probabilities[0, pred_class].item()
        
        # Step 3: Interpret results
        # Label mapping: 0 = REAL, 1 = FAKE
        prediction = "FAKE" if pred_class == 1 else "REAL"
        
        return prediction, confidence
    
    def predict_batch(self, video_paths: list) -> list:
        """
        Predict on multiple videos.
        
        Args:
            video_paths: List of video file paths
            
        Returns:
            List of tuples (prediction, confidence) for each video
        """
        results = []
        for video_path in video_paths:
            try:
                prediction, confidence = self.predict(video_path)
                results.append((prediction, confidence))
            except Exception as e:
                print(f"[✗] Error processing {video_path}: {str(e)}")
                results.append((None, None))
        return results


def main():
    """Main function - Configure paths here."""
    
    # ============================================================
    # CONFIGURATION - Edit these paths
    # ============================================================
    
    # Path to your video file
    VIDEO_PATH = r"D:\Major_Project\Train3\TestData\Fake\2.mp4" 
    #VIDEO_PATH = r"D:\Major_Project\Train3\TestData\Real\7.mp4"
    
    # Path to trained model checkpoint
    MODEL_PATH = r".\checkpoints\best_model.pth"
    
    # Device to use: "cuda" for GPU, "cpu" for CPU, or None for auto-detect
    DEVICE = None  # None = auto-detect
    
    # ============================================================
    print("Initializing Deepfake Detector...")
    # Initialize detector
    try:
        detector = DeepfakeDetector(model_path=MODEL_PATH, device=DEVICE)
    except Exception as e:
        print(f"\n[✗] Error initializing detector: {str(e)}")
        sys.exit(1)
    
    # Run prediction
    try:
        prediction, confidence = detector.predict(VIDEO_PATH)
        
        # Display results
        print("\n" + "="*60)
        print("PREDICTION RESULT")
        print("="*60)
        print(f"Video: {os.path.basename(VIDEO_PATH)}")
        print(f"Prediction: {prediction}")
        print(f"Confidence: {confidence*100:.2f}%")
        print("="*60)
        
        if prediction == "FAKE":
            print("\n⚠️  This video appears to be a DEEPFAKE!")
        else:
            print("\n✓ This video appears to be REAL.")
        
    except Exception as e:
        print(f"\n[✗] Error during prediction: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
