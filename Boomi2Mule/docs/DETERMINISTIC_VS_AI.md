# Deterministic Migration (Full Rule-Based Approach)

This project uses a **100% deterministic** approach: no AI/LLM. All conversions are implemented with Python rules, DWL generator, and expression converter.

## Rule-Based (Pure Python) – Everything

| Boomi Component | Mule 4 Equivalent | Implementation |
|-----------------|-------------------|----------------|
| Process | `<flow name="...">` | `mapping_engine` + YAML |
| HTTP Connector (inbound) | `http:listener` + config | `mapping_engine` |
| HTTP Connector (outbound) | `http:request` + config | `mapping_engine` |
| DB Connector (query) | `db:select` | `mapping_engine` |
| DB Connector (insert) | `db:insert` | `mapping_engine` |
| Global Properties | `config.yaml` | `mapping_engine` |
| Schedules | `scheduler-master` | `mapping_engine` |
| Simple field maps | DWL pass-through / object | `dwl_generator.map_to_dwl()` |
| **Complex maps** (with expressions) | DWL with expressions | `dwl_generator.map_to_dwl()` + `expression_converter.boomi_expression_to_dwl()` |
| **Formulas / Groovy / scripts** | DWL or commented placeholder | `expression_converter.script_to_dwl()` |
| **Documentation** | `migration-notes.md` | `documentation.migration_notes_from_ir()` |
| **Validation** | XML/DWL checks | `validator` (Python) |

## No AI/LLM in This Build

- There are **no** “AI-required” components in the current pipeline.
- Complex maps and scripts are converted by:
  - **DWL generator**: builds DataWeave from mapping arrays and uses the expression converter for any expression field.
  - **Expression converter**: maps known Boomi/Groovy patterns to DWL; otherwise emits a commented placeholder and pass-through for manual review.

## Extending Deterministic Rules

- Add connector types or overrides in `configs/mapping_rules.yaml`.
- Add Boomi→DWL function or pattern mappings in `rules/expression_converter.py` (`BOOMI_TO_DWL_FUNCTIONS` and expression handling).
- Add new map or script patterns in `rules/dwl_generator.py` and `rules/expression_converter.py` as needed.
