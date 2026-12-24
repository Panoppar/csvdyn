"""Loads config/rules.yaml read-only. End users never edit this file."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .hashing import Argon2Params


@dataclass(frozen=True)
class Policy:
    """Settings shared across every rule. must_hash is deliberately NOT
    here -- it lives on each Rule instead, since different file types have
    entirely different sets of sensitive columns (some have none at all).
    A single global must_hash list would force every rule to either have
    a column it doesn't have, or be exempted some other way; per-rule is
    the simpler, correct model.
    """

    max_reject_ratio: float
    salt_label: str
    unknown_columns: str  # always "drop"


@dataclass(frozen=True)
class ColumnRule:
    source: str
    target: str
    action: str  # keep | hash | format_date | age_group | split_age_sex | drop
    mode: str | None = None  # "deterministic" (Argon2id) | "sha256", only for action="hash"
    input_formats: list[str] = field(default_factory=list)
    output_format: str | None = None
    # Only for an action that fans one source column out into several
    # output columns (currently just split_age_sex). When set, these
    # names -- not `target` -- are what actually appear in the output row;
    # `target` is then just a label for the source column, unused for output.
    produced_targets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Rule:
    name: str
    description: str
    header: list[str]
    columns: list[ColumnRule]
    must_hash: list[str]  # target column names this rule must emit as hashed
    # Set together, only for a rule whose header is identical to another
    # rule's (currently just revenuebypayoropd/ipd): filename_hint is the
    # substring (case-insensitive) that disambiguates this rule from the
    # other(s) sharing its header, since header alone can't tell them
    # apart. requires_report_month flags a rule whose source file has no
    # date column of its own -- the month must come from elsewhere (see
    # rules.yaml's comment on this key).
    filename_hint: str | None = None
    requires_report_month: bool = False

    def output_columns(self) -> list[str]:
        cols: list[str] = []
        for c in self.columns:
            if c.action == "drop":
                continue
            cols.extend(c.produced_targets if c.produced_targets else [c.target])
        return cols

    def normalized_header_set(self) -> frozenset[str]:
        return frozenset(_normalize_header(h) for h in self.header)

    def mode_for_target(self, target: str) -> str:
        for c in self.columns:
            if c.target == target and c.action == "hash":
                return c.mode or "deterministic"
        return "deterministic"


@dataclass(frozen=True)
class RuleSet:
    policy: Policy
    rules: list[Rule]
    argon2: Argon2Params
    config_version: str  # sha256 of the raw file, used in manifests

    def match(self, header: list[str], filename: str | None = None) -> Rule | None:
        incoming = frozenset(_normalize_header(h) for h in header)
        candidates = [r for r in self.rules if incoming == r.normalized_header_set()]
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        # More than one rule shares this exact header (e.g.
        # revenuebypayoropd / revenuebypayoripd both export the same
        # four columns) -- header alone can't tell them apart, so fall
        # back to each candidate's filename_hint. Ambiguous or no
        # filename given: refuse rather than silently guess, since
        # picking the wrong one here would mislabel financial data.
        if filename:
            name = filename.lower()
            narrowed = [r for r in candidates if r.filename_hint and r.filename_hint.lower() in name]
            if len(narrowed) == 1:
                return narrowed[0]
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
                produced_targets=list(c.get("produced_targets", [])),
            )
            for c in rule_raw["columns"]
        ]
        rules.append(
            Rule(
                name=rule_raw["name"],
                description=rule_raw.get("description", rule_raw["name"]),
                header=list(rule_raw["match"]["header"]),
                columns=columns,
                must_hash=list(rule_raw["must_hash"]),
                filename_hint=rule_raw.get("filename_hint"),
                requires_report_month=bool(rule_raw.get("requires_report_month", False)),
            )
        )

    return RuleSet(policy=policy, rules=rules, argon2=argon2, config_version=config_version)
