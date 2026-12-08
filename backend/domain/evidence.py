"""Count-independent evidence closeness between a rubbing and its original.

The LDA tray only decides the graphical family.  Adding dozens of copies of
one original shifts class priors and decision boundaries, so sign-off must
also satisfy a fixed physical-evidence tolerance against the measured original
imprint.  Reference copy counts never enter this distance.
"""
import math
from typing import Any

from core.config import EVIDENCE_DISTANCE_LIMIT, SIGN_CONFIDENCE_MIN
from domain import excavation_registry as reg

FEATURES = ("strokes", "roundness", "spacing_mm", "forks")

# Measurement tolerances used as per-feature scales (same units as the
# descriptor columns).  They span the ordinary variation of copies struck from
# one seal while keeping genuinely boundary/divergent rubbings far away.
FEATURE_SCALES = {
    "strokes": 3.0,        # stroke count is an integer ruler reading
    "roundness": 0.10,     # dimensionless circularity
    "spacing_mm": 1.5,     # millimetre inter-stroke spacing
    "forks": 2.0,          # fork count
}

GROUP_LABELS = {"ring": "环形", "wedge": "楔形", "meander": "回纹"}

REASON_AWAITING = "AWAITING_CLASSIFICATION"
REASON_GROUP = "GROUP_MISMATCH"
REASON_CONFIDENCE = "LOW_CLASSIFICATION_CONFIDENCE"
REASON_DIVERGENCE = "EVIDENCE_DIVERGENCE"


def original_features(original: Any) -> dict[str, float]:
    """Measured readings of the used original, falling back to family canon."""
    group = original["mark_group"]
    canonical = reg.GROUP_CANONICAL[reg.MarkGroup(group)]
    values = {
        "strokes": original["strokes"] if original.get("strokes") is not None else canonical[0],
        "roundness": original["roundness"] if original.get("roundness") is not None else canonical[1],
        "spacing_mm": original["spacing_mm"] if original.get("spacing_mm") is not None else canonical[2],
        "forks": original["forks"] if original.get("forks") is not None else canonical[3],
    }
    return values


def feature_distance(sample: Any, original: Any) -> tuple[float, dict[str, float]]:
    """Normalized Euclidean distance plus the per-feature normalized gaps."""
    base = original_features(original)
    gaps: dict[str, float] = {}
    total = 0.0
    for key in FEATURES:
        gap = abs(float(sample[key]) - float(base[key])) / FEATURE_SCALES[key]
        gaps[key] = round(gap, 4)
        total += gap * gap
    return math.sqrt(total), gaps


def assess(sample: Any, original: Any, predicted_group: str | None, confidence: float | None) -> dict:
    """Evaluate every sign evidence gate and build the read-back reason."""
    distance, gaps = feature_distance(sample, original)
    evidence_close = distance <= EVIDENCE_DISTANCE_LIMIT
    group_ok = predicted_group is not None and predicted_group == original["mark_group"]
    confidence_ok = confidence is not None and confidence >= SIGN_CONFIDENCE_MIN

    checks = {
        "group_match": bool(group_ok),
        "confidence_ok": bool(confidence_ok),
        "evidence_close": bool(evidence_close),
    }
    reason_code = None
    reason = None
    group_label = GROUP_LABELS.get(original["mark_group"], original["mark_group"])
    if not group_ok:
        reason_code = REASON_GROUP
        reason = (
            f"待核缘由：判别图记类别为 {predicted_group}，与按原拓片绑定的所用原印 "
            f"{original['code']}（封签 {original['source_seal']}，{group_label}类）登记类别 "
            f"{original['mark_group']} 不相容，需人工核鉴后再签。"
        )
    elif not confidence_ok:
        reason_code = REASON_CONFIDENCE
        reason = (
            f"待核缘由：图记判别置信度 {confidence:.2f} 低于签认下限 "
            f"{SIGN_CONFIDENCE_MIN:.2f}，所用原印为 {original['code']}（封签 "
            f"{original['source_seal']}），证据尚不足以签出，需人工核鉴。"
        )
    elif not evidence_close:
        reason_code = REASON_DIVERGENCE
        reason = (
            f"待核缘由：该边界拓片的实测图记与所用原印 {original['code']}"
            f"（封签 {original['source_seal']}，{group_label}类）的特征贴近距离 "
            f"{distance:.2f} 超过容差 {EVIDENCE_DISTANCE_LIMIT:.2f}"
            f"（各特征归一偏差 {gaps}）。同一原印补录再多参考份数也只扩充参考集，"
            f"不能改变本件与原印的证据距离，故不可签出，转人工待核。"
        )

    return {
        "distance": round(distance, 4),
        "distance_limit": EVIDENCE_DISTANCE_LIMIT,
        "close": evidence_close,
        "reason_code": reason_code,
        "reason": reason,
        "checks": checks,
        "feature_gaps": gaps,
    }


def readback_status(dossier: Any, original: Any, prediction: Any) -> dict:
    """Payload for GET /rubbings/{code} so the used seal and hold reason read back."""
    used = {
        "used_original": original["code"],
        "used_source_seal": original["source_seal"],
        "original_mark_group": original["mark_group"],
        "original_features": original_features(original),
    }
    if prediction is None:
        return {
            **used,
            "status": "awaiting_discrimination",
            "reason_code": REASON_AWAITING,
            "reason": f"拓片已登记并派单判别，尚未回读图记结果；所用原印为 {original['code']}"
                      f"（封签 {original['source_seal']}），判别完成后给出待核缘由。",
            "evidence_distance": None,
            "distance_limit": EVIDENCE_DISTANCE_LIMIT,
            "close_enough": None,
            "checks": {},
        }
    verdict = assess(dossier, original, prediction["predicted_group"], prediction["confidence"])
    if verdict["reason_code"] is None:
        status = "ready_to_sign"
        reason = None
    else:
        status = "pending_verification"
        reason = verdict["reason"]
    return {
        **used,
        "status": status,
        "reason_code": verdict["reason_code"],
        "reason": reason,
        "evidence_distance": verdict["distance"],
        "distance_limit": verdict["distance_limit"],
        "close_enough": verdict["close"],
        "checks": verdict["checks"],
        "feature_gaps": verdict["feature_gaps"],
    }
