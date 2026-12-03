"""Loads config/rules.yaml read-only. End users never edit this file."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .hashing import Argon2Params


@dataclass(frozen=True)
class Policy:
    must_hash: list[str]
    max_reject_ratio: float
    salt_label: str
    unknown_columns: str  # always "drop"


@dataclass(frozen=True)
class ColumnRule:
    source: str
    target: str
    action: str  # keep | hash | format_date | drop
    mode: str | None = None
    input_formats: list[str] = field(default_factory=list)
    output_format: str | None = None


@dataclass(frozen=True)
class Rule:
    name: str
    description: str
    header: list[str]
    columns: list[ColumnRule]

    def output_columns(self) -> list[str]:
        return [c.target for c in self.columns if c.action != "drop"]

    def normalized_header_set(self) -> frozenset[str]:
        return frozenset(_normalize_header(h) for h in self.header)


@dataclass(frozen=True)
class RuleSet:
    policy: Policy
    rules: list[Rule]
    argon2: Argon2Params
    config_version: str  # sha256 of the raw file, used in manifests

    def match(self, header: list[str]) -> Rule | None:
        incoming = frozenset(_normalize_header(h) for h in header)
        for rule in self.rules:
            if incoming == rule.normalized_header_set():
                return rule
        return None


def _normalize_header(value: str) -> str:
    return value.strip().lower()


def _app_root() -> Path:
    """Directory the program was installed into (PyInstaller one-folder
    layout: config/ sits next to the executable / this package)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_rules_path() -> Path:
    return _app_root() / "config" / "rules.yaml"


def load_ruleset(path: Path | None = None) -> RuleSet:
    path = path or default_rules_path()
    raw_bytes = path.read_bytes()
    import hashlib

    config_version = hashlib.sha256(raw_bytes).hexdigest()[:16]

    data = yaml.safe_load(raw_bytes.decode("utf-8"))

    policy_raw = data["policy"]
    if policy_raw.get("unknown_columns") != "drop":
        raise ValueError("policy.unknown_columns must be 'drop' (mandatory)")
    policy = Policy(
        must_hash=list(policy_raw["must_hash"]),
        max_reject_ratio=float(policy_raw["max_reject_ratio"]),
        salt_label=str(policy_raw["salt_label"]),
        unknown_columns=policy_raw["unknown_columns"],
    )

    argon2_raw = data.get("argon2", {})
    argon2 = Argon2Params(
        time_cost=int(argon2_raw.get("time_cost", 3)),
        memory_cost=int(argon2_raw.get("memory_cost", 65536)),
        parallelism=int(argon2_raw.get("parallelism", 4)),
        hash_len=int(argon2_raw.get("hash_len", 32)),
    )

    rules: list[Rule] = []
    for rule_raw in data["rules"]:
        columns = [
            ColumnRule(
                source=c["source"],
                target=c["target"],
                action=c["action"],
                mode=c.get("mode"),
                input_formats=list(c.get("input_formats", [])),
                output_format=c.get("output_format"),
            )
            for c in rule_raw["columns"]
        ]
        rules.append(
            Rule(
                name=rule_raw["name"],
                description=rule_raw.get("description", rule_raw["name"]),
                header=list(rule_raw["match"]["header"]),
                columns=columns,
            )
        )

    return RuleSet(policy=policy, rules=rules, argon2=argon2, config_version=config_version)
