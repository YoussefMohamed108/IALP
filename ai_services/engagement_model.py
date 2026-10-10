from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small


TASKS = ("boredom", "engagement", "confusion", "frustration")
IMAGE_SIZE = 96
TEMPORAL_IMAGE_SIZE = 160
TEMPORAL_FRAMES = 8
IMAGE_MEAN = (0.485, 0.456, 0.406)
IMAGE_STD = (0.229, 0.224, 0.225)


class EngagementNet(nn.Module):
    """Compact four-head CNN for DAiSEE ordinal affect labels."""

    def __init__(self, *, pretrained: bool = False) -> None:
        super().__init__()
        weights = MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        backbone = mobilenet_v3_small(weights=weights)
        self.features = backbone.features
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.dropout = nn.Dropout(0.25)
        self.classifier = nn.Linear(576, len(TASKS) * 4)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.pool(self.features(images)).flatten(1)
        return self.classifier(self.dropout(features)).reshape(-1, len(TASKS), 4)


class TemporalEngagementNet(nn.Module):
    """MobileNetV3 clip classifier using full-frame and face-region temporal cues.

    Four-dimensional input is accepted for backward-compatible snapshot inference;
    production inference uses ``[batch, frames, channels, height, width]`` clips.
    """

    def __init__(self, *, pretrained: bool = False) -> None:
        super().__init__()
        weights = MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        backbone = mobilenet_v3_small(weights=weights)
        self.features = backbone.features
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.frame_projection = nn.Sequential(
            nn.Linear(576 * 2, 256),
            nn.LayerNorm(256),
            nn.Hardswish(),
            nn.Dropout(0.20),
        )
        self.temporal = nn.GRU(256, 128, batch_first=True, bidirectional=True)
        self.attention = nn.Sequential(nn.Linear(256, 96), nn.Tanh(), nn.Linear(96, 1))
        self.dropout = nn.Dropout(0.30)
        self.classifier = nn.Linear(256 * 2, len(TASKS) * 4)
        self.register_buffer("output_bias", torch.zeros(len(TASKS), 4))

    def encode_views(self, images: torch.Tensor) -> torch.Tensor:
        """Return concatenated scene and central face/upper-body MobileNet features."""
        height, width = images.shape[-2:]
        y_end = max(1, int(height * 0.86))
        x_start = int(width * 0.12)
        x_end = max(x_start + 1, int(width * 0.88))
        focus = F.interpolate(
            images[:, :, :y_end, x_start:x_end],
            size=(height, width),
            mode="bilinear",
            align_corners=False,
        )
        joined = torch.cat((images, focus), dim=0)
        encoded = self.pool(self.features(joined)).flatten(1)
        full, focused = encoded.chunk(2, dim=0)
        return torch.cat((full, focused), dim=1)

    def classify_features(self, features: torch.Tensor) -> torch.Tensor:
        projected = self.frame_projection(features)
        temporal, _hidden = self.temporal(projected)
        attention = torch.softmax(self.attention(temporal), dim=1)
        attentive = torch.sum(temporal * attention, dim=1)
        pooled = torch.mean(temporal, dim=1)
        logits = self.classifier(self.dropout(torch.cat((attentive, pooled), dim=1)))
        return logits.reshape(-1, 4, 4) + self.output_bias

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        if images.dim() == 4:
            images = images.unsqueeze(1)
        batch, frames, channels, height, width = images.shape
        encoded = self.encode_views(images.reshape(batch * frames, channels, height, width))
        return self.classify_features(encoded.reshape(batch, frames, -1))
