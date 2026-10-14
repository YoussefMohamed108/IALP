"""Research-only heterogeneous feature transfer; not installed automatically.

The two domains have distinct feature spaces: frozen IALP R3D (512) and the
CMOSE author's I3D features (1024). Only the class space is shared. No camera
inference ever depends on downloading CMOSE data or extracting I3D features.
"""
import torch
from torch import nn


class TransferHead(nn.Module):
    def __init__(self, target_mean, target_std, source_mean, source_std, weight, bias):
        super().__init__()
        for name, value in (("target_mean", target_mean), ("target_std", target_std),
                            ("source_mean", source_mean), ("source_std", source_std),
                            ("baseline_weight", weight), ("baseline_bias", bias)):
            self.register_buffer(name, value.detach().clone().float())
        self.target_adapter = nn.Sequential(nn.Linear(512, 128), nn.GELU(), nn.Dropout(.2), nn.Linear(128, 512))
        self.source_adapter = nn.Sequential(nn.Linear(1024, 512), nn.LayerNorm(512), nn.GELU(),
                                            nn.Dropout(.2), nn.Linear(512, 512))
        self.shared = nn.Linear(512, 4)
        with torch.no_grad():
            nn.init.zeros_(self.target_adapter[-1].weight)
            nn.init.zeros_(self.target_adapter[-1].bias)
            # Exact baseline logits before learning, despite standardization.
            self.shared.weight.copy_(weight * target_std[None, :])
            self.shared.bias.copy_(bias + weight @ target_mean)

    def target_embedding(self, features):
        normalized = (features - self.target_mean) / self.target_std
        return normalized + self.target_adapter(normalized)

    def source_embedding(self, features):
        return self.source_adapter((features - self.source_mean) / self.source_std)

    def forward(self, features):
        return self.shared(self.target_embedding(features))

    def from_source(self, features):
        return self.shared(self.source_embedding(features))

    def baseline(self, features):
        return torch.nn.functional.linear(features, self.baseline_weight, self.baseline_bias)


def train_statistics(features):
    if features.ndim != 2 or len(features) < 2 or not torch.isfinite(features).all():
        raise ValueError("Expected finite training vectors")
    return features.mean(0), features.std(0).clamp_min(.05)


def class_centroids(features, labels):
    if features.ndim != 2 or labels.shape != (len(features),) or not all((labels == i).any() for i in range(4)):
        raise ValueError("All four training classes are required")
    return torch.stack([features[labels == i].mean(0) for i in range(4)])


def centroid_loss(embedding, labels, training_centroids):
    present = [i for i in range(4) if (labels == i).any()]
    if not present:
        raise ValueError("Empty source batch")
    return torch.stack([(embedding[labels == i].mean(0) - training_centroids[i]).square().mean()
                        for i in present]).mean()
