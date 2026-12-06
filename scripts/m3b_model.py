"""Deterministic one-feature, L2-regularized multinomial softmax."""

from dataclasses import dataclass
from math import exp, fsum, log, sqrt

CLASSES = ("FLAT", "BEAR", "BULL")
TIE_TOLERANCE = 1e-12
GRADIENT_TOLERANCE = 1e-7
MAX_UPDATES = 20_000
STEP = 0.5
C = 1


def softmax(logits):
    offset = max(logits)
    exponents = tuple(exp(value - offset) for value in logits)
    total = fsum(exponents)
    return tuple(value / total for value in exponents)


def classify(probabilities):
    best = max(probabilities)
    return next(
        name
        for name, p in zip(CLASSES, probabilities, strict=True)
        if best - p <= TIE_TOLERANCE
    )


def scaler(samples):
    center = fsum(samples) / len(samples)
    variance = fsum((value - center) ** 2 for value in samples) / len(samples)
    return center, variance, sqrt(variance) or 1.0


@dataclass(frozen=True)
class Fit:
    status: str
    updates: int = 0
    center: float | None = None
    variance: float | None = None
    scale: float | None = None
    weights: tuple = ()
    intercepts: tuple = ()
    max_gradient: float | None = None
    objective: float | None = None

    def probabilities(self, score):
        if self.status != "converged":
            raise ValueError(f"cannot predict from {self.status} fit")
        z = (float(score) - self.center) / self.scale
        return softmax(
            tuple(w * z + b for w, b in zip(self.weights, self.intercepts, strict=True))
        )


def fit(scores, labels, *, max_updates=MAX_UPDATES):
    target = [CLASSES.index(label) for label in labels]
    if len(scores) != len(target):
        raise ValueError("feature and label lengths differ")
    if len(set(target)) != len(CLASSES):
        return Fit("missing_train_class")
    raw = list(map(float, scores))
    center, variance, scale = scaler(raw)
    samples = [(value - center) / scale for value in raw]
    n = len(samples)
    weights, intercepts = (0.0,) * 3, (0.0,) * 3
    for updates in range(max_updates + 1):
        dw, db = [0.0] * 3, [0.0] * 3
        loss = 0.0
        for x, label in zip(samples, target, strict=True):
            logits = tuple(w * x + b for w, b in zip(weights, intercepts, strict=True))
            probabilities = softmax(logits)
            offset = max(logits)
            loss += (
                offset
                - logits[label]
                + log(fsum(exp(value - offset) for value in logits))
            )
            for i, p in enumerate(probabilities):
                residual = p - (i == label)
                dw[i] += residual * x
                db[i] += residual
        dw = tuple(
            value / n + weight / (n * C)
            for value, weight in zip(dw, weights, strict=True)
        )
        db = tuple(value / n for value in db)
        max_gradient = max(abs(value) for value in (*dw, *db))
        if max_gradient <= GRADIENT_TOLERANCE or updates == max_updates:
            objective = loss / n + fsum(weight**2 for weight in weights) / (2 * n * C)
            return Fit(
                "converged" if max_gradient <= GRADIENT_TOLERANCE else "not_converged",
                updates,
                center,
                variance,
                scale,
                weights,
                intercepts,
                max_gradient,
                objective,
            )
        weights = tuple(
            weight - STEP * gradient
            for weight, gradient in zip(weights, dw, strict=True)
        )
        intercepts = tuple(
            value - STEP * gradient
            for value, gradient in zip(intercepts, db, strict=True)
        )
    raise AssertionError("iteration bound was not checked")
