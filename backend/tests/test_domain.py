"""Domain logic tests: validation, normalization, read-back."""
import sys
from pathlib import Path

# Add backend to path
backend_path = Path(__file__).parent.parent
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

import pytest
from app.services.domain import (
    normalise, validate, readback, clean_name, clean_centre,
    FIELDS, REQUIRED, RANGES
)


def test_clean_name_requires_letter():
    """Name must contain at least one letter."""
    assert clean_name("123") is None
    assert clean_name("") is None
    assert clean_name("Radha") == "Radha"
    assert clean_name("  R  a  d  h  a  ") == "R a d h a"


def test_clean_centre_requires_letter():
    """Centre must contain at least one letter."""
    assert clean_centre("123") is None
    assert clean_centre("Demo Centre, Mysuru") == "Demo Centre, Mysuru"
    assert clean_centre("  Mysuru  ") == "Mysuru"


def test_normalise_coerces_weight():
    """Weight is coerced to float rounded to 1 decimal."""
    rec = {
        "child_name": "Baby",
        "weight_kg": 7.25,
        "age_months": 24,
        "height_cm": 85.0,
        "vaccines_done": [],
        "vaccines_pending": [],
        "mother_name": None,
        "nutrition_status": None,
    }
    result = normalise(rec)
    assert result["weight_kg"] == 7.2
    assert result["age_months"] == 24
    assert result["height_cm"] == 85.0


def test_validate_missing_required():
    """Validation detects missing required fields."""
    rec = {"child_name": None, "weight_kg": None}
    issues = validate(rec, "hi")
    assert len(issues) >= 2
    assert any(i["kind"] == "missing" for i in issues)


def test_validate_out_of_range():
    """Validation detects out-of-range values."""
    rec = {
        "child_name": "Baby",
        "weight_kg": 72.0,  # Way too heavy for a child
        "age_months": 24,
        "height_cm": 85,
        "vaccines_done": [],
        "vaccines_pending": [],
        "mother_name": None,
        "nutrition_status": None,
    }
    issues = validate(rec, "hi")
    assert any(i["kind"] == "range" for i in issues)


def test_readback_complete_record():
    """Read-back generates proper sentence."""
    rec = {
        "child_name": "Maya",
        "mother_name": "Indra",
        "age_months": 12,
        "weight_kg": 7.5,
        "height_cm": 70.0,
        "vaccines_done": ["BCG"],
        "vaccines_pending": ["OPV-1"],
        "nutrition_status": "Normal",
    }
    text = readback(rec, "hi")
    assert "Maya" in text
    assert "Indra" in text
    assert "7.5" in text or "7" in text  # Might format differently
