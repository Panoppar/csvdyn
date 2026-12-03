"""Spec section 6: the full processing flow must never open a network
connection. We patch the two primitives any network I/O would go through
and make them raise -- if csvdyn's pipeline still succeeds, it proves no
connection attempt happened.
"""

import socket
from pathlib import Path

import pytest

from csvdyn.config import load_ruleset
from csvdyn.controller import build_preview, process_file

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "appointmentlist.csv"


def _boom(*args, **kwargs):
    raise AssertionError("network connection attempted during a supposedly offline operation")


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _boom)
    monkeypatch.setattr(socket, "create_connection", _boom)


def test_process_file_full_flow_opens_no_network_connection(tmp_path: Path):
    rs = load_ruleset()
    outcome = process_file(SAMPLE, rs, output_dir=tmp_path)
    assert outcome.success


def test_build_preview_opens_no_network_connection():
    rs = load_ruleset()
    preview = build_preview(SAMPLE, rs)
    assert preview.matched
