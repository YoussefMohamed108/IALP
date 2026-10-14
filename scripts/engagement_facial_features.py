"""Shared, explicit OpenFace measurement schema for CMOSE and local DAiSEE.

Missing tracking remains visible through masks; it is never a fabricated gaze.
"""
import csv
import io

import numpy as np

FRAMES = 64
SPAN = 8.8
AU = (1, 2, 4, 5, 6, 7, 9, 10, 12, 14, 15, 17, 20, 23, 25, 26, 45)
CONTINUOUS = ("gaze_angle_x", "gaze_angle_y", "pose_Rx", "pose_Ry", "pose_Rz") + tuple(f"AU{value:02}_r" for value in AU)
DERIVED = ("left_eye_aspect_ratio", "right_eye_aspect_ratio", "mouth_opening_ratio")
NAMES = CONTINUOUS + DERIVED + tuple("delta_" + name for name in CONTINUOUS + DERIVED) + ("tracking_confidence", "tracking_valid")
REQUIRED = ("timestamp", "confidence", "success") + CONTINUOUS + tuple(f"{axis}_{i}" for axis in ("x", "y") for i in range(36, 68))


def read_csv(blob):
    reader = csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))
    fields = [name.strip() for name in reader.fieldnames or []]
    if len(fields) != len(set(fields)) or set(REQUIRED) - set(fields):
        raise ValueError("Missing/duplicated OpenFace measurement columns")
    rows = [{key.strip(): value.strip() for key, value in row.items()} for row in reader]
    if not rows:
        raise ValueError("Empty OpenFace CSV")
    return rows


def aspect(points):
    return (np.linalg.norm(points[1] - points[5]) + np.linalg.norm(points[2] - points[4])) / max(2 * np.linalg.norm(points[0] - points[3]), 1e-6)


def sequences(rows, target_times=None):
    times = np.asarray([float(row["timestamp"]) for row in rows], dtype=np.float64)
    if not np.isfinite(times).all() or len(times) < FRAMES or np.any(np.diff(times) <= 0):
        raise ValueError("Insufficient or nonmonotonic feature timestamps")
    if target_times is None:
        if times[-1] - times[0] < SPAN - .1:
            raise ValueError("Source duration too short for 8.8-second window")
        center = (times[0] + times[-1]) / 2
        grid = np.linspace(center - SPAN / 2, center + SPAN / 2, FRAMES)
        selected = np.searchsorted(times, grid).clip(1, len(times) - 1)
        selected -= np.abs(times[selected - 1] - grid) < np.abs(times[selected] - grid)
    else:
        if len(rows) != FRAMES:
            raise ValueError("Local extraction must preserve all 64 input frames")
        grid = np.asarray(target_times, dtype=np.float64)
        if grid.shape != (FRAMES,) or np.any(np.diff(grid) <= 0) or abs(grid[-1] - grid[0] - SPAN) > .12:
            raise ValueError("Local source-time grid mismatch")
        selected = np.arange(FRAMES)
    if len(set(selected.tolist())) != FRAMES:
        raise ValueError("Temporal window repeats source frames")
    physical, confidence, valid = [], [], []
    for index in selected:
        row = rows[index]
        values = np.asarray([float(row[name]) for name in CONTINUOUS], dtype=np.float32)
        points = np.asarray([[float(row[f"x_{i}"]), float(row[f"y_{i}"])] for i in range(36, 68)])
        conf = float(row["confidence"])
        tracked = float(row["success"]) == 1 and np.isfinite(conf) and conf >= .8
        tracked = tracked and np.isfinite(values).all() and np.isfinite(points).all()
        if tracked:
            eye_left, eye_right = aspect(points[:6]), aspect(points[6:12])
            mouth = np.linalg.norm(points[30] - points[26]) / max(np.linalg.norm(points[28] - points[24]), 1e-6)  # 66/62 over 64/60
            derived = np.clip([eye_left, eye_right, mouth], 0, [2, 2, 4])
            values[:5] = np.clip(values[:5], -np.pi, np.pi)
            values[5:] = np.clip(values[5:], 0, 5)
            physical.append(np.concatenate((values, derived)).astype(np.float32))
        else:
            physical.append(np.zeros(25, dtype=np.float32))
        confidence.append(np.clip(conf, 0, 1) if np.isfinite(conf) else 0.)
        valid.append(float(tracked))
    physical = np.asarray(physical)
    mask = np.asarray(valid, dtype=np.float32)
    delta = np.zeros_like(physical)
    delta[1:] = np.diff(physical, axis=0) / np.diff(grid)[:, None]
    delta[1:] *= (mask[1:] * mask[:-1])[:, None]
    # Keep failure gaps; no forward filling or bridging derivatives across gaps.
    result = np.concatenate((physical, delta, np.asarray(confidence)[:, None], mask[:, None]), axis=1).astype(np.float32)
    if result.shape != (FRAMES, len(NAMES)) or not np.isfinite(result).all():
        raise ValueError("Invalid common feature sequence")
    return result, {"tracking_valid_fraction": float(mask.mean()), "source_duration_seconds": float(times[-1] - times[0]),
        "window_seconds": float(grid[-1] - grid[0]), "distinct_frames": FRAMES}
