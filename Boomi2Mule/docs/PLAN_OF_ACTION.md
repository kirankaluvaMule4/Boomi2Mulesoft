# Plan of Action: Boomi to MuleSoft 4.0 Migration Tool

## 1. Executive Summary

This document defines the plan for a **Python-based migration framework** that:

- Migrates **Dell Boomi** integration processes to **MuleSoft 4.0**.
- Uses a **100% deterministic approach**: no LLM; all conversions via Python rules, DWL generator, and expression converter.
- Applies **deterministic code** for: global variables, connectors, flows, **all** maps (simple and complex), scripts/formulas, documentation (template-based), and validation (Python-only).

## 2. Migration Strategy: Deterministic Pipeline

| Phase | Input | Output | Automation |
|-------|--------|--------|------------|
| **1. Discovery** | Boomi ZIP/XML | Analysis report + IR | 100% Python |
| **2. Deterministic migration** | IR | Mule 4 project (flows, config, DWL, docs) | 100% Python |
| **3. Validation** | Generated project | Validation report | 100% Python |

- **IR** = Intermediate Representation (unified model of Boomi process).
- **Mapping engine** applies YAML rules for process, connectors, global properties, schedules.
- **DWL generator** produces DataWeave 2.x for every map (simple and complex) using mapping specs and the **expression converter** for Boomi-style expressions.
- **Expression converter** maps Boomi/Groovy functions and patterns to DWL deterministically; unknown scripts get a commented placeholder.
- **Documentation** is generated from IR via a fixed template. **Validation** is XML/DWL checks in Python.

## 3. Deterministic Components

### Orchestrator

- Receives Boomi process IR.
- Runs mapping engine → Mule generator (with docs) → validator.
- No agents or LLM.

### Rule-Based (Pure Python)

| Component | Implementation |
|-----------|----------------|
| Process → Flow | `mapping_engine` + YAML |
| HTTP/DB connectors | `mapping_engine` |
| Global properties | `mapping_engine` → `config.yaml` |
| Schedules | `mapping_engine` |
| **All maps** | `dwl_generator.map_to_dwl()` |
| **Expressions in maps** | `expression_converter.boomi_expression_to_dwl()` |
| **Scripts/Formulas** | `expression_converter.script_to_dwl()` |
| **Documentation** | `documentation.migration_notes_from_ir()` |
| **Validation** | `validator.validate_mule_xml()`, `validate_dwl()`, `validate_project_dir()` |

## 4. Implementation Roadmap (Deterministic)

### Phase 1: Core Pipeline

- [x] CLI + packaging
- [x] Boomi parser (ZIP/XML/JSON → IR)
- [x] IR model
- [x] Mule generator (flows, config, DWL in XML)
- [x] Global properties → config.yaml
- [x] Mapping engine (YAML-driven)
- [x] Deterministic DWL for **all** maps (`dwl_generator`)
- [x] Deterministic expression/script conversion (`expression_converter`)
- [x] Template-based migration notes
- [x] Python-only validation

### Phase 2: Extensibility and Hardening

- [ ] Additional connector types (Salesforce, etc.) via rules
- [ ] More Boomi→DWL function mappings in `expression_converter`
- [ ] Gap report (optional: list components that used fallback/placeholder)
- [ ] CI/CD and golden tests

## 5. Success Metrics and Limitations

- **Target**: Full migration of structure and mappings via deterministic rules; complex custom logic may appear as commented placeholders for manual review.
- **Limitations**: Highly custom Boomi scripts may need manual refinement; Mule-specific tuning remains post-migration.

This plan aligns the tool with the **updated** document: **all migration steps are done with the deterministic approach**.
