# Boomi to MuleSoft 4.0 Migration Tool

**100% deterministic** Python framework for migrating **Dell Boomi** integration processes to **MuleSoft 4.0**. No LLM or API keys required: all conversions use rules, templates, and deterministic DWL/expression converters.

## Overview

- **Fully deterministic**: Pure Python for flows, connectors, configs, global properties, **all** maps (simple and complex), and scripts/formulas.
- **Rule-driven**: YAML mapping rules + deterministic DWL generator and Boomi→DataWeave expression converter.
- **Template-based docs**: Migration notes generated from IR. Python-only validation.

## Architecture

```
Boomi Export (ZIP/XML) → IR (parser) → Mapping Engine (rules) → Mule 4 Project
                              ↓                    ↓
                         Analysis report    DWL + config + docs
                                              + validation
```

| Boomi Component      | Mule 4 Equivalent   | How |
|----------------------|---------------------|-----|
| Process              | `<flow name="">`    | Rules |
| HTTP Connector       | `http:listener` / request | Rules |
| DB Connector         | `db:select` / `db:insert` | Rules |
| Global Properties    | `config.yaml`       | Rules |
| Schedules            | `scheduler-master`  | Rules |
| Simple field maps    | DWL                 | `dwl_generator` |
| Complex maps (with expressions) | DWL         | `dwl_generator` + `expression_converter` |
| Formulas/Scripts     | DWL (or commented placeholder) | `expression_converter` |
| Documentation       | `migration-notes.md` | Template from IR |
| Validation           | XML/DWL checks      | `validator` (Python) |

## Installation

```bash
cd Boomi2Mule
pip install -e .
```

No API keys or optional LLM dependencies needed for the deterministic pipeline.

## CLI Usage

**Intended flow: your Boomi export (ZIP or folder of XML) in → Mule 4 project out. No JSON in the flow.**

```bash
# One command: Boomi ZIP or folder of XML → Mule 4 project
boomi-mule migrate full path/to/boomi_export.zip --out path/to/mule_output
# or a folder that contains Boomi process .xml files:
boomi-mule migrate full path/to/folder_with_xml --out path/to/mule_output
```

- **Input:** A `.zip` file (Boomi export) or a **folder** that contains Boomi process **.xml** files.
- **Output:** Target directory with Mule 4 structure (flows, config, DWL, docs). No JSON unless you use `--save-analysis`.

Optional flags:

- `--no-docs` — skip `migration-notes.md`
- `--no-validate` — skip validation
- `--save-analysis` — also write IR as JSON under `output/analysis/` (for debugging only)

## Configuration

`configs/settings.yaml`:

```yaml
migration:
  connectors: [http, database, salesforce]
output:
  include_docs: true
  base_path: src/main/mule
  resources_path: src/main/resources
validation:
  run_after_generate: true
```

`configs/mapping_rules.yaml` defines Boomi → Mule 4 mappings (process, connectors, global properties, schedules).

**Note:** The repo includes `data/samples/process_sample.json` only for testing without a real Boomi export. For real use, your **input is always a ZIP or folder of Boomi XML**; the tool reads those and writes the Mule 4 structure.

## Project Structure

```
boomi-mule-migrator/
├── pyproject.toml
├── README.md
├── configs/
│   ├── settings.yaml
│   └── mapping_rules.yaml
├── src/boomi_mule_migrator/
│   ├── cli.py
│   ├── boomi/parser.py
│   ├── ir/model.py
│   ├── rules/
│   │   ├── mapping_engine.py   # Deterministic rules
│   │   ├── dwl_generator.py    # All maps → DWL
│   │   └── expression_converter.py  # Boomi formulas → DWL
│   ├── mule/
│   │   ├── generator.py
│   │   ├── documentation.py   # Template-based notes
│   │   └── validator.py       # Python-only validation
│   └── ai/orchestrator.py     # Deterministic pipeline runner
├── tests/
├── data/samples/
└── docs/
```

## Documentation

- [docs/PLAN_OF_ACTION.md](docs/PLAN_OF_ACTION.md) — Plan (updated for full deterministic approach)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Components and data flow
- [docs/DETERMINISTIC_VS_AI.md](docs/DETERMINISTIC_VS_AI.md) — What is rule-based (everything in this build)
- [docs/BOOMI_TO_MULE_DEVELOPMENT_REFERENCE.md](docs/BOOMI_TO_MULE_DEVELOPMENT_REFERENCE.md) — **Development reference**: POM dependencies, flow connectors, global config, YAML variables, DWL tags, mapping strategies, triggers, subprocesses, connector→Mule mapping, RAML/API (10-point guide)

## License

MIT
