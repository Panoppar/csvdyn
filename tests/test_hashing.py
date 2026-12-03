import os

from csvdyn.hashing import hash_value_deterministic, hash_value_random, is_valid_hash_or_empty


def test_deterministic_hash_is_reproducible():
    a = hash_value_deterministic("HN00001", "hn", salt_label="v1")
    b = hash_value_deterministic("HN00001", "hn", salt_label="v1")
    assert a == b


def test_deterministic_hash_differs_by_column():
    a = hash_value_deterministic("0811111111", "phone", salt_label="v1")
    b = hash_value_deterministic("0811111111", "nok_phone", salt_label="v1")
    assert a != b


def test_deterministic_hash_differs_by_salt_label():
    a = hash_value_deterministic("HN00001", "hn", salt_label="v1")
    b = hash_value_deterministic("HN00001", "hn", salt_label="v2")
    assert a != b


def test_deterministic_hash_needs_no_environment_variables():
    # Guard against any hidden env-based secret: hashing must work from a
    # completely clean environment.
    saved = dict(os.environ)
    try:
        os.environ.clear()
        result = hash_value_deterministic("HN00001", "hn", salt_label="v1")
        assert len(result) == 64
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_hash_is_valid_hex_of_expected_length():
    h = hash_value_deterministic("x", "hn")
    assert is_valid_hash_or_empty(h)
    assert is_valid_hash_or_empty("")
    assert not is_valid_hash_or_empty("not-hex!!")
    assert not is_valid_hash_or_empty("abc")


def test_random_hash_mode_still_available_and_nondeterministic():
    a = hash_value_random("HN00001")
    b = hash_value_random("HN00001")
    assert a != b
