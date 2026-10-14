"""Research temporal facial encoder with ordinal evidence added to frozen R3D.

No changes to application inference until an independently verified promotion.
"""
import torch
from torch import nn
from torch.nn import functional as F


def feature_statistics(values):
    if values.ndim != 3 or values.shape[-1] != 52 or not torch.isfinite(values).all():
        raise ValueError("Expected finite 52-dimensional facial sequences")
    valid = values[:, :, -1] > .5
    if not valid.any():
        raise ValueError("No valid training facial measurements")
    mean, std = torch.zeros(52, device=values.device), torch.ones(52, device=values.device)
    physical = values[:, :, :25][valid]
    mean[:25], std[:25] = physical.mean(0), physical.std(0).clamp_min(.01)
    velocity_valid = valid.clone()
    velocity_valid[:, 0] = False
    velocity_valid[:, 1:] &= valid[:, :-1]
    motion = values[:, :, 25:50][velocity_valid]
    if len(motion) < 2:
        raise ValueError("Insufficient consecutive valid training measurements")
    mean[25:50], std[25:50] = motion.mean(0), motion.std(0).clamp_min(.01)
    return mean, std


class ResidualTemporal(nn.Module):
    def __init__(self, dilation):
        super().__init__()
        self.layers = nn.Sequential(nn.Conv1d(64, 64, 3, padding=dilation, dilation=dilation), nn.GroupNorm(8, 64),
            nn.GELU(), nn.Dropout(.1), nn.Conv1d(64, 64, 3, padding=dilation, dilation=dilation), nn.GroupNorm(8, 64), nn.GELU())

    def forward(self, value):
        return value + self.layers(value)


class FacialEncoder(nn.Module):
    def __init__(self, mean, std):
        super().__init__()
        self.register_buffer("mean", mean.detach().clone())
        self.register_buffer("std", std.detach().clone())
        self.input = nn.Conv1d(52, 64, 1)
        self.temporal = nn.Sequential(*(ResidualTemporal(dilation) for dilation in (1, 2, 4, 8)))
        self.projection = nn.Sequential(nn.Linear(128, 128), nn.GELU(), nn.Linear(128, 64))

    def representation(self, values):
        mask = values[:, :, -1:]
        normalized = ((values - self.mean) / self.std).clamp(-8, 8)
        velocity_mask = mask.clone()
        velocity_mask[:, 0] = 0
        velocity_mask[:, 1:] = mask[:, 1:] * mask[:, :-1]
        normalized = torch.cat((normalized[:, :, :25] * mask, normalized[:, :, 25:50] * velocity_mask,
                                normalized[:, :, 50:]), dim=-1)
        hidden = self.temporal(self.input(normalized.transpose(1, 2)))
        # Empty tracking windows produce no facial evidence representation.
        pool_mask = mask.transpose(1, 2)
        mean = (hidden * pool_mask).sum(-1) / pool_mask.sum(-1).clamp_min(1)
        maximum = hidden.masked_fill(pool_mask < .5, -1e4).amax(-1)
        maximum = torch.where(pool_mask.sum(-1) > 0, maximum, torch.zeros_like(maximum))
        return torch.cat((mean, maximum), dim=-1)

    def forward(self, values):
        return F.normalize(self.projection(self.representation(values)), dim=-1)


class OrdinalEvidence(nn.Module):
    def __init__(self, prior, r3d_mean, r3d_std):
        super().__init__()
        if prior.shape != (4,) or not (prior > 0).all() or not torch.isclose(prior.sum(), torch.tensor(1., device=prior.device)):
            raise ValueError("Four positive training class priors required")
        self.register_buffer("prior", prior.clone())
        self.register_buffer("r3d_mean", r3d_mean.clone())
        self.register_buffer("r3d_std", r3d_std.clone())
        self.spatial = nn.Sequential(nn.Linear(512, 32), nn.GELU())
        self.score = nn.Sequential(nn.Linear(160, 64), nn.GELU(), nn.Dropout(.1), nn.Linear(64, 1))
        nn.init.zeros_(self.score[-1].weight)
        nn.init.zeros_(self.score[-1].bias)
        cuts = torch.logit(prior.cumsum(0)[:-1])
        self.cut_start = nn.Parameter(cuts[0].clone())
        self.cut_gaps = nn.Parameter(torch.log(torch.expm1(cuts.diff())))
        self.evidence_strength = nn.Parameter(torch.tensor(-3., device=prior.device))

    def forward(self, facial_representation, r3d_features, baseline_logits, tracking_fraction):
        spatial = self.spatial(((r3d_features - self.r3d_mean) / self.r3d_std).clamp(-8, 8))
        score = self.score(torch.cat((facial_representation, spatial), dim=-1))
        cuts = torch.cat((self.cut_start.view(1), self.cut_start + F.softplus(self.cut_gaps).cumsum(0)))
        cumulative_logits = score - cuts
        above = torch.sigmoid(cumulative_logits)
        probability = torch.cat((1 - above[:, :1], above[:, :-1] - above[:, 1:], above[:, -1:]), dim=-1).clamp_min(1e-7)
        evidence = probability.log() - self.prior.log()
        # Poor/absent tracking cannot invent a large facial correction.
        strength = 2 * torch.sigmoid(self.evidence_strength) * tracking_fraction[:, None]
        return baseline_logits + strength * evidence, cumulative_logits


def supervised_contrastive(embeddings, labels, temperature=.15):
    z = F.normalize(embeddings, dim=-1)
    diagonal = torch.eye(len(z), dtype=torch.bool, device=z.device)
    similarity = (z @ z.T / temperature).masked_fill(diagonal, -1e4)
    positive = (labels[:, None] == labels[None, :]) & ~diagonal
    count = positive.sum(1)
    valid = count > 0
    if not valid.any():
        raise ValueError("Contrastive batch has no positive pairs")
    log_probability = similarity - torch.logsumexp(similarity, dim=1, keepdim=True)
    return (-(log_probability * positive).sum(1) / count.clamp_min(1))[valid].mean()
