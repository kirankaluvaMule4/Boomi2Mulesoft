"""Tests for IR model and parser."""

import json
from pathlib import Path

import pytest

from boomi_mule_migrator.ir.model import IRProcess, IRFlow, IRConnector, ConnectorType
from boomi_mule_migrator.boomi.parser import parse_boomi_export


def test_parse_sample_json():
    sample = Path(__file__).parent.parent / "data" / "samples" / "process_sample.json"
    if not sample.exists():
        pytest.skip("Sample file not found")
    processes = parse_boomi_export(sample)
    assert len(processes) == 1
    proc = processes[0]
    assert proc.name == "OrderSync"
    assert len(proc.flows) == 1
    flow = proc.flows[0]
    assert len(flow.steps) == 3
    assert proc.global_properties
    assert any(gp.key == "api.host" for gp in proc.global_properties)


def test_ir_process_get_all_maps():
    from boomi_mule_migrator.ir.model import IRFlow, IRStep, IRMap

    m = IRMap(id="m1", mappings=[{"source": "a", "target": "b"}], is_simple=True)
    flow = IRFlow(id="f1", name="f", steps=[IRStep(id="s1", step_type="map", map_ref=m)])
    proc = IRProcess(id="p1", name="p", flows=[flow])
    assert len(proc.get_all_maps()) == 1
