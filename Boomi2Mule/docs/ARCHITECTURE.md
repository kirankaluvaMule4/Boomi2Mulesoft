# Architecture: Boomi to MuleSoft 4.0 Migrator (Deterministic)

## High-Level Flow

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────────┐
│ Boomi Export    │────▶│ Intermediate     │────▶│ MuleSoft 4.0        │
│ (ZIP / XML)     │     │ Representation   │     │ Project             │
└─────────────────┘     └──────────────────┘     └─────────────────────┘
        │                         │                          │
        ▼                         ▼                          ▼
   Parse & Analyze      Mapping Engine              Generator + Docs
   (parser.py)          (rules + DWL + expr)       + Validator
```

## Components (All Deterministic)

### 1. Boomi Parser (`boomi/parser.py`)

- **Input**: Boomi export (ZIP with XML/JSON, or single file/directory).
- **Output**: IR (process, flows, steps, connectors, maps, scripts, global properties, schedules).
- **Responsibilities**: Extract and normalize into IR; no LLM.

### 2. Intermediate Representation (`ir/model.py`)

- **Purpose**: Language-agnostic model of a Boomi process.
- **Entities**: Process, Flow, Step, Connector, Map, Script, GlobalProperty, Schedule.
- **Use**: Consumed only by the mapping engine and generator.

### 3. Mapping Engine (`rules/mapping_engine.py`)

- **Input**: IR + `mapping_rules.yaml`.
- **Output**: RuleResult (flows, config entries, global properties, schedules, **dwl_stubs** for every map and script).
- **Responsibilities**: Process→flow, connector→Mule connector, global properties→config, schedules; for every map step call `dwl_generator.map_to_dwl()`; for every script step call `expression_converter.script_to_dwl()`. No gaps for “AI”; all handled in Python.

### 4. DWL Generator (`rules/dwl_generator.py`)

- **Input**: IR Map (mappings with optional expressions).
- **Output**: DataWeave 2.0 script string.
- **Responsibilities**: Generate DWL for simple and complex maps; use `expression_converter.boomi_expression_to_dwl()` for expression fields.

### 5. Expression Converter (`rules/expression_converter.py`)

- **Input**: Boomi expression string or script content (e.g. Groovy/formula).
- **Output**: DWL snippet or commented placeholder.
- **Responsibilities**: Map known Boomi/Groovy functions to DWL; string concat, ternary, null coalesce; unknown logic → comment + pass-through.

### 6. Mule Generator (`mule/generator.py`)

- **Input**: IR + RuleResult (including dwl_stubs keyed by step_id).
- **Output**: Mule 4 XML flows, `config.yaml`, `.dwl` files, and optionally `docs/migration-notes.md`.
- **Responsibilities**: Emit valid Mule 4 structure; embed DWL from RuleResult into `<ee:transform>`.

### 7. Documentation (`mule/documentation.py`)

- **Input**: IR Process.
- **Output**: `migration-notes.md` string (template-based).
- **Responsibilities**: List flows, steps, global properties, schedules; no LLM.

### 8. Validator (`mule/validator.py`)

- **Input**: Generated project directory or XML/DWL content.
- **Output**: Validation result (passed/failed, issues list).
- **Responsibilities**: XML well-formedness, Mule/DWL expectations; all in Python.

### 9. Orchestrator (`ai/orchestrator.py`)

- **Input**: IR Process, output path, options (include_docs, run_validation).
- **Output**: Generated file list, RuleResult, validation result.
- **Responsibilities**: Run mapping engine → generator → optional validation; no LLM or agents.

## Data Flow (Full Pipeline)

1. User runs `boomi-mule migrate full ./export.zip --out ./out`.
2. CLI parses export → IR; writes analysis (optional).
3. Orchestrator runs mapping engine on IR → RuleResult (with all DWL stubs).
4. Generator writes XML, config, DWL, and migration-notes.md.
5. Validator runs on output directory; result reported.
6. No LLM or external API calls.

## Deterministic Boundaries

- **Everything** is deterministic: structure, connectors, config, **all** maps, **all** scripts/formulas, docs, validation.
- See [DETERMINISTIC_VS_AI.md](DETERMINISTIC_VS_AI.md) (updated to “all deterministic”).
