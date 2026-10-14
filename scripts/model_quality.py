"""Shared quality gates: explicit labels, uncertainty, and no test-set selection."""
import math

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, log_loss
from scipy.special import softmax


def wilson_interval(successes, total, z=1.959963984540054):
    if not total:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    width = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [max(0., center - width), min(1., center + width)]


def assert_disjoint(splits):
    names = list(splits)
    for index, name in enumerate(names):
        values = set(splits[name])
        if len(values) != len(splits[name]):
            raise ValueError(f"Duplicate identities in {name}")
        for other in names[index + 1:]:
            if values.intersection(splits[other]):
                raise ValueError(f"Dataset overlap between {name} and {other}")


def classification_metrics(labels, logits):
    labels = np.asarray(labels)
    predicted = np.asarray(logits).argmax(1)
    matrix = confusion_matrix(labels, predicted, labels=list(range(4)))
    recall = np.diag(matrix) / np.maximum(matrix.sum(1), 1)
    return {
        "accuracy": float(accuracy_score(labels, predicted)),
        "accuracy_ci95": wilson_interval(int((labels == predicted).sum()), len(labels)),
        "balanced_accuracy": float(recall.mean()),
        "macro_f1": float(f1_score(labels, predicted, labels=list(range(4)), average="macro", zero_division=0)),
        "nll": float(log_loss(labels, softmax(logits, axis=1), labels=list(range(4)))),
        "per_class_recall": recall.tolist(), "confusion_matrix": matrix.tolist(),
        "majority_accuracy": float(np.bincount(labels, minlength=4).max() / len(labels)),
        "samples": len(labels),
    }


def engagement_acceptance(validation, old_validation, test, old_test):
    validation_improved = (validation["accuracy"] > old_validation["accuracy"]
                           and validation["macro_f1"] >= old_validation["macro_f1"])
    test_improved = (test["accuracy"] > max(old_test["accuracy"], test["majority_accuracy"])
                     and test["macro_f1"] >= old_test["macro_f1"])
    return {"validation_improved": validation_improved, "test_improved": test_improved,
            "meets_reference": test["accuracy"] >= .6359,
            "promotable": bool(validation_improved and test_improved)}
