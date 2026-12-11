"""Cockcroft-Gault renal clearance (CrCl) calculator."""

from __future__ import annotations

from typing import Any, Dict


_FEMALE_ALIASES = {"f", "female", "femme", "woman", "w"}
_MALE_ALIASES = {"m", "male", "homme", "man", "h"}


def _classify_renal_function(crcl: float) -> str:
    if crcl >= 90.0:
        return "normal (>= 90 mL/min)"
    if crcl >= 60.0:
        return "mildly decreased (60-89 mL/min)"
    if crcl >= 30.0:
        return "moderately decreased (30-59 mL/min)"
    if crcl >= 15.0:
        return "severely decreased (15-29 mL/min)"
    return "kidney failure (< 15 mL/min)"


def renal_clearance(
    age: float,
    weight_kg: float,
    sex: str,
    creatinine_mg_dl: float,
) -> Dict[str, Any]:
    """Compute estimated creatinine clearance (mL/min) using Cockcroft-Gault.

    Formula:
        CrCl = ((140 - age) * weight_kg) / (72 * creatinine_mg_dl) * factor
        where factor = 0.85 for female, 1.0 for male.
    """
    if age is None or age <= 0 or age > 120:
        raise ValueError("age must be between 1 and 120 years.")
    if weight_kg is None or weight_kg <= 0:
        raise ValueError("weight_kg must be > 0.")
    if creatinine_mg_dl is None or creatinine_mg_dl <= 0:
        raise ValueError("creatinine_mg_dl must be > 0.")

    norm_sex = (sex or "").strip().lower()
    if norm_sex in _FEMALE_ALIASES:
        canonical_sex = "female"
        sex_factor = 0.85
    elif norm_sex in _MALE_ALIASES:
        canonical_sex = "male"
        sex_factor = 1.0
    else:
        raise ValueError("sex must be 'male'/'m'/'homme' or 'female'/'f'/'femme'.")

    crcl = ((140.0 - float(age)) * float(weight_kg)) / (72.0 * float(creatinine_mg_dl)) * sex_factor
    crcl_rounded = round(crcl, 2)

    return {
        "tool": "renal_clearance",
        "formula": "Cockcroft-Gault",
        "crcl_ml_min": crcl_rounded,
        "unit": "mL/min",
        "sex_factor": sex_factor,
        "renal_function_category": _classify_renal_function(crcl_rounded),
        "inputs": {
            "age": float(age),
            "weight_kg": float(weight_kg),
            "sex": canonical_sex,
            "creatinine_mg_dl": float(creatinine_mg_dl),
        },
    }
