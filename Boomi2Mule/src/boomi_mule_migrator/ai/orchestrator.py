"""
Orchestrator: runs the full deterministic migration pipeline.
100% Python: parse -> rules -> generate -> docs -> validate. No LLM.
"""

from pathlib import Path
from typing import Any

from boomi_mule_migrator.ir.model import IRProcess
from boomi_mule_migrator.rules.mapping_engine import MappingEngine, RuleResult
from boomi_mule_migrator.mule.generator import MuleGenerator
from boomi_mule_migrator.mule.validator import validate_project_dir
from boomi_mule_migrator.mule.xml_fixer import fix_flow_xml_files_in_project


class Orchestrator:
    """
    Deterministic pipeline: IR -> mapping engine -> Mule generator -> docs -> validation.
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        rules_path: str | Path | None = None,
    ) -> None:
        self.config = config or {}
        self.mapping_engine = MappingEngine(rules_path)
        out_cfg = self.config.get("output", {})
        self.mule_generator = MuleGenerator(
            base_path=out_cfg.get("base_path", "src/main/mule"),
            resources_path=out_cfg.get("resources_path", "src/main/resources"),
        )

    def run_deterministic(self, process: IRProcess) -> RuleResult:
        """Run deterministic rules: IR -> RuleResult (flows, config, DWL stubs)."""
        return self.mapping_engine.apply(process)

    def run_full(
        self,
        process: IRProcess,
        out_dir: str | Path,
        include_docs: bool = True,
        run_validation: bool = True,
        fix_xml: bool = True,
    ) -> dict[str, Any]:
        """Full deterministic pipeline: rules -> generate files -> docs -> validation."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        rule_result = self.run_deterministic(process)
        include_docs = self.config.get("output", {}).get("include_docs", include_docs)
        generated = self.mule_generator.generate(process, rule_result, out_dir, include_docs=include_docs)
        validation: dict[str, Any] = {}
        if run_validation and generated:
            validation = validate_project_dir(out_dir)
            if not validation.get("passed") and fix_xml:
                fix_flow_xml_files_in_project(out_dir)
                validation = validate_project_dir(out_dir)
        return {
            "generated_files": [str(p) for p in generated],
            "rule_result": rule_result,
            "validation": validation,
        }
