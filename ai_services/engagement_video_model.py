from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F
from torchvision.models.video import R2Plus1D_18_Weights, R3D_18_Weights, r2plus1d_18, r3d_18


VIDEO_IMAGE_SIZE = 112
VIDEO_INPUT_FRAMES = 8
VIDEO_MODEL_FRAMES = 16
VIDEO_MEAN = (0.43216, 0.394666, 0.37645)
VIDEO_STD = (0.22803, 0.22145, 0.216989)


class EngagementVideoNet(nn.Module):
    """Kinetics-pretrained 3D ResNet for four-level ordinal engagement."""

    def __init__(self, *, pretrained: bool = False, aligned_faces: bool = False, backbone_name: str = "r3d_18") -> None:
        super().__init__()
        self.output_size = VIDEO_IMAGE_SIZE
        self.input_frames = VIDEO_INPUT_FRAMES
        self.aligned_faces = aligned_faces
        self.backbone_name = backbone_name
        if backbone_name == "r2plus1d_18":
            weights = R2Plus1D_18_Weights.DEFAULT if pretrained else None
            self.backbone = r2plus1d_18(weights=weights)
        else:
            weights = R3D_18_Weights.DEFAULT if pretrained else None
            self.backbone = r3d_18(weights=weights)
        feature_count = self.backbone.fc.in_features
        self.backbone.fc = nn.Sequential(nn.Dropout(0.35), nn.Linear(feature_count, 4))
        self.register_buffer("output_bias", torch.zeros(4))

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        # Browser and cached inputs are [B,T,C,H,W]. The upper central crop
        # preserves face, gaze, head-pose, and posture cues while discarding much
        # of the unrelated room background.
        batch, frames, channels, height, width = images.shape
        if self.aligned_faces:
            focused = images
        else:
            y_end = max(1, int(height * 0.90))
            x_start = int(width * 0.10)
            x_end = max(x_start + 1, int(width * 0.90))
            focused = images[:, :, :, :y_end, x_start:x_end]
        focused = focused.reshape(batch * frames, channels, focused.shape[-2], focused.shape[-1])
        focused = F.interpolate(
            focused,
            size=(self.output_size, self.output_size),
            mode="bilinear",
            align_corners=False,
        )
        focused = focused.reshape(batch, frames, channels, self.output_size, self.output_size)
        if frames == self.input_frames:
            focused = torch.repeat_interleave(focused, 2, dim=1)
        video = focused.permute(0, 2, 1, 3, 4).contiguous()
        return self.backbone(video) + self.output_bias
