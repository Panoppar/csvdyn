"""Age-group bucketing: classifies a numeric age into one of a fixed set
of bands instead of passing the raw age through. Reduces a single-year
granularity (which, combined with other columns, can narrow down to a
specific person) to a coarser, non-identifying band.
"""

from __future__ import annotations

# (low, high, label) -- high=None means "and above". Boundaries match the
# bands given by the person who requested this (00-04, 05-09, ..., 60+).
AGE_BUCKETS: list[tuple[int, int | None, str]] = [
    (0, 4, "00-04"),
    (5, 9, "05-09"),
    (10, 14, "10-14"),
    (15, 17, "15-17"),
    (18, 22, "18-22"),
    (23, 29, "23-29"),
    (30, 39, "30-39"),
    (40, 49, "40-49"),
    (50, 59, "50-59"),
    (60, None, "60+"),
]


def age_to_group(value: str) -> str | None:
    """Returns the bucket label for a numeric age string, or None if the
    value isn't a valid non-negative integer age -- callers should treat
    None as a row-level rejection, not silently pass the raw value through.
    """
    try:
        age = int(value.strip())
    except ValueError:
        return None
    if age < 0:
        return None
    for low, high, label in AGE_BUCKETS:
        if high is None:
            if age >= low:
                return label
        elif low <= age <= high:
            return label
    return None
