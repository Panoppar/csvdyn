from csvdyn.age_groups import age_to_group


def test_boundaries_match_each_band_exactly():
    cases = {
        "0": "00-04", "4": "00-04",
        "5": "05-09", "9": "05-09",
        "10": "10-14", "14": "10-14",
        "15": "15-17", "17": "15-17",
        "18": "18-22", "22": "18-22",
        "23": "23-29", "29": "23-29",
        "30": "30-39", "39": "30-39",
        "40": "40-49", "49": "40-49",
        "50": "50-59", "59": "50-59",
        "60": "60+", "95": "60+", "150": "60+",
    }
    for age_str, expected in cases.items():
        assert age_to_group(age_str) == expected, f"age {age_str} should map to {expected}"


def test_whitespace_is_tolerated():
    assert age_to_group("  45  ") == "40-49"


def test_negative_age_is_rejected():
    assert age_to_group("-1") is None


def test_non_numeric_age_is_rejected():
    assert age_to_group("forty-five") is None
    assert age_to_group("") is None
