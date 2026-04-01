"""Tests for deterministic mapping engine."""

from pathlib import Path

import pytest

from boomi_mule_migrator.ir.model import IRProcess, IRFlow, IRStep, IRConnector, IRMap, IRGlobalProperty, ConnectorType
from boomi_mule_migrator.rules.mapping_engine import MappingEngine, RuleResult


@pytest.fixture
def sample_process():
    flow = IRFlow(
        id="f1",
        name="OrderSync",
        steps=[
            IRStep(
                id="s1",
                step_type="connector",
                name="HTTP",
                connector=IRConnector(id="c1", type=ConnectorType.HTTP, direction="inbound", config={"path": "/api"}),
            ),
            IRStep(
                id="s2",
                step_type="map",
                name="Map",
                map_ref=IRMap(id="m1", mappings=[{"source": "id", "target": "orderId"}], is_simple=True),
            ),
        ],
    )
    return IRProcess(
        id="p1",
        name="OrderSync",
        flows=[flow],
        global_properties=[IRGlobalProperty(key="api.url", value="https://example.com")],
    )


@pytest.fixture
def rules_path():
    p = Path(__file__).parent.parent / "configs" / "mapping_rules.yaml"
    return p if p.exists() else None


def test_mapping_engine_apply(sample_process, rules_path):
    if not rules_path:
        pytest.skip("configs/mapping_rules.yaml not found")
    engine = MappingEngine(rules_path)
    result = engine.apply(sample_process)
    assert isinstance(result, RuleResult)
    assert result.flows
    assert result.global_properties.get("api.url") == "https://example.com"
