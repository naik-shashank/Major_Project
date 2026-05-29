# model.py

import torch
import torch.nn as nn
from torchvision import models

class ResNeXtLSTM(nn.Module):
    """
    The deepfake detection model combining a ResNeXt CNN feature extractor
    with an LSTM to process temporal sequences of frames.
    """
    def __init__(self, num_classes: int = 2, latent_dim: int = 2048, lstm_layers: int = 1,
                 hidden_dim: int = 2048, bidirectional: bool = False, pretrained: bool = True):
        super().__init__()
        
        # Load the pretrained ResNeXt-50 model
        # The logic handles both modern (weights) and legacy (pretrained) APIs
        try:
            if pretrained:
                weights = models.ResNeXt50_32X4D_Weights.DEFAULT
                backbone = models.resnext50_32x4d(weights=weights)
            else:
                backbone = models.resnext50_32x4d(weights=None)
        except AttributeError:
            # Fallback for older torchvision versions
            backbone = models.resnext50_32x4d(pretrained=pretrained)

        # We'll use the CNN as a feature extractor, so we remove its final classifier layers
        self.backbone = nn.Sequential(*list(backbone.children())[:-2])
        
        # An adaptive pooling layer to ensure a fixed-size feature vector from the CNN
        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))

        # The LSTM layer to process sequences of frame features
        self.lstm = nn.LSTM(
            input_size=latent_dim,
            hidden_size=hidden_dim,
            num_layers=lstm_layers,
            bidirectional=bidirectional,
            batch_first=True  # This is crucial for our [B, S, C, H, W] data format
        )
        
        self.relu = nn.LeakyReLU()
        self.dropout = nn.Dropout(0.4)

        # The final classifier head
        # The input dimension doubles if the LSTM is bidirectional
        linear_input_dim = hidden_dim * 2 if bidirectional else hidden_dim
        self.classifier = nn.Linear(linear_input_dim, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Defines the forward pass of the model.
        
        Args:
            x: Input tensor with shape [Batch, Sequence, Channels, Height, Width]
        
        Returns:
            Logits tensor with shape [Batch, num_classes]
        """
        B, S, C, H, W = x.shape
        # Reshape for CNN processing: treat sequence frames as a batch
        x = x.view(B * S, C, H, W)

        # 1. Extract features from each frame using the CNN backbone
        features = self.backbone(x)         # Shape: [B*S, 2048, h, w]
        pooled_features = self.avgpool(features) # Shape: [B*S, 2048, 1, 1]
        
        # 2. Reshape for the LSTM
        # Flatten the feature vector for each frame
        lstm_input = pooled_features.view(B, S, -1) # Shape: [B, S, 2048]
        
        # 3. Process the sequence with the LSTM
        # The lstm returns output and a tuple of (hidden_state, cell_state)
        lstm_output, _ = self.lstm(lstm_input) # Shape: [B, S, hidden_dim]
        
        # 4. Get the feature vector from the last time step of the LSTM
        last_step_features = lstm_output[:, -1, :] # Shape: [B, hidden_dim]
        
        # 5. Pass through the final classifier
        x = self.dropout(self.relu(last_step_features))
        logits = self.classifier(x) # Shape: [B, num_classes]
        
        return logits


def freeze_backbone(model: ResNeXtLSTM, freeze: bool = True):
    """
    Helper function to set the `requires_grad` status of the CNN backbone parameters.
    """
    print(f"[info] {'Freezing' if freeze else 'Unfreezing'} CNN backbone parameters.")
    for param in model.backbone.parameters():
        param.requires_grad = not freeze