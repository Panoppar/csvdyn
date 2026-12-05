"""Argon2id hashing with NO pepper/secret of any kind.

Phase 1 decision (see SECURITY.md A4): there is no secret key anywhere in
this program. The "deterministic" mode below derives its salt only from
non-secret values (a fixed label plus the column name), so the same input
value in the same column always hashes to the same output, on any machine,
with zero key provisioning. This is explicitly NOT anonymization -- see
SECURITY.md for why low-entropy values (HN, phone numbers) remain guessable.

There must be no CSV_PEPPER, pepper_env, keyring, or Credential Manager
code anywhere in this codebase. test_no_pepper.py enforces that by
grepping the source tree.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from argon2.low_level import Type, hash_secret_raw

HASH_SCHEME_VERSION = "argon2id-nopepper-v1"


@dataclass(frozen=True)
class Argon2Params:
    time_cost: int = 3
    memory_cost: int = 65536  # KiB
    parallelism: int = 4
    hash_len: int = 32

    def as_manifest_dict(self) -> dict:
        return {
            "time_cost": self.time_cost,
            "memory_cost": self.memory_cost,
            "parallelism": self.parallelism,
            "hash_len": self.hash_len,
        }


DEFAULT_PARAMS = Argon2Params()


def deterministic_salt(salt_label: str, column_name: str) -> bytes:
    """Derive a 16-byte salt from non-secret values only.

    salt = SHA-256("csvdyn:" + salt_label + ":" + column_name)[:16]
    """
    material = f"csvdyn:{salt_label}:{column_name}".encode("utf-8")
    return hashlib.sha256(material).digest()[:16]


def hash_value_deterministic(
    value: str,
    column_name: str,
    salt_label: str = "v1",
    params: Argon2Params = DEFAULT_PARAMS,
) -> str:
    """Hash `value` deterministically. Same value + same column + same
    salt_label + same params => same hex digest, always, on any machine.
    Different column name or different salt_label => different digest.
    """
    salt = deterministic_salt(salt_label, column_name)
    raw = hash_secret_raw(
        secret=value.encode("utf-8"),
        salt=salt,
        time_cost=params.time_cost,
        memory_cost=params.memory_cost,
        parallelism=params.parallelism,
        hash_len=params.hash_len,
        type=Type.ID,
    )
    return raw.hex()


def hash_value_random(
    value: str,
    params: Argon2Params = DEFAULT_PARAMS,
) -> str:
    """Non-deterministic hash with a random salt, stored alongside the hash
    as "<salt_hex>:<hash_hex>". Kept for completeness; the appointment-list
    rule uses the deterministic mode, not this one.
    """
    salt = secrets.token_bytes(16)
    raw = hash_secret_raw(
        secret=value.encode("utf-8"),
        salt=salt,
        time_cost=params.time_cost,
        memory_cost=params.memory_cost,
        parallelism=params.parallelism,
        hash_len=params.hash_len,
        type=Type.ID,
    )
    return f"{salt.hex()}:{raw.hex()}"


def hash_value_sha256(value: str) -> str:
    """Plain, unsalted SHA-256 hex digest -- used only for VN/AN-style visit
    identifiers, by explicit request, instead of Argon2id. These are join
    keys rather than direct patient identifiers like HN, and don't need a
    deliberately slow cost function. Still fully guessable by brute force
    if the value space is small -- same caveat as deterministic Argon2id
    hashing, actually more so since there is no cost factor at all. See
    SECURITY.md.
    """
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


SHA256_HEX_LEN = 64  # hashlib.sha256().hexdigest() is always 64 hex chars


def hash_hex_pattern(hash_len: int = DEFAULT_PARAMS.hash_len) -> str:
    """Regex pattern matching a deterministic-mode hash's hex output."""
    return rf"^[0-9a-f]{{{hash_len * 2}}}$"


def is_valid_hex_string_or_empty(value: str, num_hex_chars: int) -> bool:
    if value == "":
        return True
    if len(value) != num_hex_chars:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


def is_valid_hash_or_empty(value: str, hash_len: int = DEFAULT_PARAMS.hash_len) -> bool:
    return is_valid_hex_string_or_empty(value, hash_len * 2)
