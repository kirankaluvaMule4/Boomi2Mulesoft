"""Tests for Mule generator."""

import tempfile
from pathlib import Path

from boomi_mule_migrator.ir.model import IRProcess, IRFlow, IRStep, IRGlobalProperty
from boomi_mule_migrator.rules.mapping_engine import RuleResult
from boomi_mule_migrator.mule.generator import MuleGenerator, generate_mule_project


def test_generate_mule_project():
    proc = IRProcess(
        id="p1",
        name="TestFlow",
        flows=[IRFlow(id="f1", name="test-flow", steps=[])],
        global_properties=[IRGlobalProperty(key="key1", value="value1")],
    )
    result = RuleResult()
    result.flows = [{"name": "test-flow", "steps": [{"type": "http_listener", "config_ref": "http-config", "path": "/api"}]}]
    result.global_properties = {"key1": "value1"}
    result.config_entries = {"properties": result.global_properties}
    with tempfile.TemporaryDirectory() as d:
        paths = generate_mule_project(proc, result, d)
        assert paths
        xml_path = next((p for p in paths if p.suffix == ".xml"), None)
        assert xml_path and xml_path.exists()
        content = xml_path.read_text()
        assert "test-flow" in content
        assert "http:listener" in content
