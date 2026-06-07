from __future__ import annotations

from typing import Dict, Any


def clamp01(x: float) -> float:
    if x != x:  # NaN
        return 0.0
    if x < 0.0:
        return 0.0
    if x > 1.0:
        return 1.0
    return float(x)


def language_risk_label_from_score(composite_score: float) -> str:
    """Map composite score to risk labels.

    < 0.4  -> LANGUAGE_DELAY_HIGH_RISK
    0.4-<0.7 -> LANGUAGE_DELAY_LOW_RISK
    >= 0.7 -> NORMAL
    """
    if composite_score < 0.4:
        return "LANGUAGE_DELAY_HIGH_RISK"
    if composite_score < 0.7:
        return "LANGUAGE_DELAY_LOW_RISK"
    return "NORMAL"


def normalize_ratio(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def average(values) -> float:
    vals = [v for v in values if v is not None]
    if not vals:
        return 0.0
    return float(sum(vals) / len(vals))


def compute_eye_emotion_metric_score(focus_percent: float, emotion_consistency: float, emotion_penalty_applies: bool) -> float:
    """Metric #8 (Hardware + Emotion) normalized to 0..1.

    Spec intent:
    - Eye Focus (% time eyes focused) as 0..1 raw
    - Emotion stability: consistency score with 0.5 penalty if Sad/Angry/Stressed

    We combine them into one final 0..1 metric so total language metrics stay at 8.
    """
    # focus_percent expected 0..1
    focus_score = clamp01(focus_percent)

    # Apply penalty to emotion consistency when dysregulated emotions are present
    penalty = 0.5 if emotion_penalty_applies else 0.0
    emotion_score = clamp01(max(0.0, emotion_consistency - penalty))

    # simple average (both are equally important)
    return clamp01((focus_score + emotion_score) / 2.0)

