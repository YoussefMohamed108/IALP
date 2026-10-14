"""Experimental compact spatial/temporal candidate; not auto-selected at runtime."""
import torch
from torch import nn
from .engagement_model import TemporalEngagementNet


class EngagementTCN(nn.Module):
    def __init__(self, pretrained=False):
        super().__init__()
        self.encoder = TemporalEngagementNet(pretrained=pretrained)
        self.register_buffer("feature_mean", torch.zeros(1152))
        self.register_buffer("feature_std", torch.ones(1152))
        self.project = nn.Sequential(nn.Linear(1152, 128), nn.LayerNorm(128), nn.GELU(), nn.Dropout(.35))
        self.temporal = nn.Sequential(nn.Conv1d(128, 128, 3, padding=1), nn.GELU(), nn.Dropout(.35),
                                      nn.Conv1d(128, 128, 3, padding=2, dilation=2), nn.GELU())
        self.head = nn.Sequential(nn.Dropout(.5), nn.Linear(256, 4))

    def from_features(self, features: torch.Tensor) -> torch.Tensor:
        projected = self.project((features - self.feature_mean) / self.feature_std)
        sequence = self.temporal(projected.transpose(1, 2))
        return self.head(torch.cat([sequence.mean(-1), sequence.amax(-1)], dim=-1))

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        batch, frames, channels, height, width = images.shape
        features = self.encoder.encode_views(images.reshape(batch*frames, channels, height, width))
        return self.from_features(features.reshape(batch, frames, 1152))
