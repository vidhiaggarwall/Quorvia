"""SUMO discovery and safety-gate classification tests."""

from __future__ import annotations

import pytest

from app.domain.traffic.models import PhaseId
from app.simulation import discovery
from app.simulation.sumo_adapter import classify_phase_name, clearance_start_index

PHASE_NAMES = ["NS", "NS_yellow", "all_red_to_EW", "EW", "EW_yellow", "all_red_to_NS"]


def test_classify_phase_name() -> None:
    assert classify_phase_name("NS") == ("green", PhaseId.NS_THROUGH)
    assert classify_phase_name("EW") == ("green", PhaseId.EW_THROUGH)
    assert classify_phase_name("NS_yellow") == ("clearance", None)
    assert classify_phase_name("all_red_to_NS") == ("clearance", None)
    assert classify_phase_name("something_else") == ("unknown", None)


def test_clearance_start_precedes_target_green() -> None:
    assert clearance_start_index(PHASE_NAMES, PhaseId.EW_THROUGH) == 1
    assert clearance_start_index(PHASE_NAMES, PhaseId.NS_THROUGH) == 4


def test_require_sumo_binary_explains_how_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "find_sumo_binary", lambda: None)
    with pytest.raises(discovery.SumoUnavailableError, match=r"\[sumo\]"):
        discovery.require_sumo_binary()


def test_discovery_returns_a_binary_when_sumo_installed() -> None:
    binary = discovery.find_sumo_binary()
    netconvert = discovery.find_netconvert_binary()
    if binary is None:
        pytest.skip("SUMO not installed on this host (expected in CI without the sumo extra)")
    assert binary.is_file()
    assert netconvert is not None and netconvert.is_file()
