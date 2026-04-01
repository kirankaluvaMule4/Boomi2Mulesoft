# DFS-Based Boomi XML Traversal Guide

## Goal

This document defines one deterministic algorithm to traverse Boomi process XML and reconstruct execution flow for Mule generation:

- **Algorithm:** Branch-Aware Depth-First Search (DFS)
- **Input:** Boomi process XML (`<process><shapes>...</shapes></process>`)
- **Output:** Ordered flow paths (main, error, branch), connector usage, subprocess calls, and conversion-ready metadata

---

## Why DFS for Boomi XML

Boomi process design is a directed graph:

- Each `<shape>` is a **node**
- Each `<dragpoint toShape="...">` is a **directed edge**
- Try/Catch, Default, Decision routes are branch edges with labels (`identifier`, `text`)

DFS is best because it:

1. Traces complete end-to-end execution paths.
2. Handles branching naturally (Try/Catch).
3. Produces deterministic output when edges are sorted with fixed priority.
4. Works for small and large process graphs.

---

## Example Reference (Your Process)

Process: `EmployeeHub_HR_Process_Scheduler`

Screenshot used for visual verification:

![EmployeeHub HR Scheduler Flow](../assets/c__Users_Kiran.Kaluva_AppData_Roaming_Cursor_User_workspaceStorage_1085e129ba1f8c223201c699ee1dd756_images_image-fce92b49-aa5f-4e20-9ae3-9584a018d5df.png)

XML-based logical flow:

```mermaid
flowchart LR
  A[Start shape1] --> B[Set Properties shape4]
  B --> C[Try/Catch shape9]
  C -->|Try/default| D[DB Stored Procedure shape6]
  D --> E[Stop shape7]
  C -->|Catch/error| F[Set Error Property shape2]
  F --> G[Process Route shape5<br/>Common Process Route]
  G --> H[Stop shape10]
```

This matches the screenshot:
- Main path: Start -> Set Properties -> Try -> DB -> Stop
- Catch path: Try/Catch -> Set Error -> Common Process Route -> Stop

---

## Data Model for Traversal

Build these structures from XML:

```text
Node:
  id            (shape@name, e.g., shape9)
  type          (shape@shapetype, e.g., catcherrors)
  label         (shape@userlabel or shape@name)
  config        (shape/configuration subtree)

Edge:
  src           (shape id)
  dst           (dragpoint@toShape)
  identifier    (dragpoint@identifier, optional)
  text          (dragpoint@text, optional)
```

Indexes:

- `nodesById: dict[str, Node]`
- `outEdges: dict[str, list[Edge]]`
- `inDegree: dict[str, int]`

---

## Deterministic DFS Algorithm

### Step 1: Parse shapes and edges

1. Parse all `<shape>` into `Node`.
2. For each shape, parse `<dragpoint>` into `Edge`.
3. Ignore edges with `toShape="unset"`.

### Step 2: Find entry node

1. Prefer node with `type == "start"`.
2. Fallback: node with `inDegree == 0`.

### Step 3: Sort branch edges (deterministic)

Use fixed priority:

1. Try/default edges (`identifier="default"` or `text="Try"`)
2. Unlabeled/normal edges
3. Catch/error edges (`identifier="error"` or `text="Catch"`)

This keeps traversal output stable across runs.

### Step 4: DFS traversal

For each node:

1. Record node semantics (connector, process route, properties, etc.).
2. If node is `stop`, close current path.
3. Else recurse through sorted outgoing edges.

### Step 5: Loop protection

Track:

- `visitedEdgesInPath` to avoid edge-revisit loops.
- `recursionStack` to detect cycles and annotate loop paths.

---

## Pseudocode

```python
def traverse_boomi_process(xml_root):
    nodes_by_id, out_edges, in_degree = build_graph(xml_root)
    start = find_start(nodes_by_id, in_degree)

    result = {
        "paths": [],
        "connectors": [],
        "process_routes": [],
        "variables": set(),
        "errors": []
    }

    def edge_priority(edge):
        ident = (edge.identifier or "").lower()
        text = (edge.text or "").lower()
        if ident == "default" or text == "try":
            return 1
        if ident == "error" or text == "catch":
            return 3
        return 2

    def dfs(node_id, path, visited_edges, stack):
        node = nodes_by_id[node_id]
        path_now = path + [node_id]

        extract_semantics(node, result)  # connectoraction, processroute, documentproperties

        if node.type == "stop":
            result["paths"].append(path_now)
            return

        edges = sorted(out_edges.get(node_id, []), key=edge_priority)
        if not edges:
            result["paths"].append(path_now)
            return

        for e in edges:
            if e.dst == "unset":
                continue
            edge_key = (e.src, e.dst, e.identifier, e.text)
            if edge_key in visited_edges:
                continue
            if e.dst in stack:
                result["paths"].append(path_now + [f"LOOP->{e.dst}"])
                continue

            branch_tag = e.identifier or e.text or "flow"
            dfs(
                e.dst,
                path_now + [f"[{branch_tag}]"],
                visited_edges | {edge_key},
                stack | {node_id}
            )

    dfs(start, [], set(), set())
    return result
```

---

## How to Apply in Your Converter

### A) Build graph extraction module

Create module: `parser/graph_builder.py`

- Input: one process XML text
- Output: `Graph(nodes, edges, startNodeId)`

### B) Build DFS traversal module

Create module: `analysis/dfs_traverser.py`

- Input: `Graph`
- Output:
  - ordered `paths`
  - connector usage list
  - subprocess calls
  - property/variable candidates

### C) Feed downstream generators

1. **Flow XML generator**: use ordered paths to create Mule flow structure.
2. **POM dependency resolver**: scan connector nodes found during DFS.
3. **Global config generator**: add connector global elements from discovered connectors.
4. **YAML generator**: include variables detected from process/document/execution references.

---

## Tag Handling Rules During DFS

Use these rules when visiting each node type:

- `shapetype="connectoraction"`  
  Extract `connectorType`, `actionType`, `connectionId`, `operationId`.

- `shapetype="processroute"`  
  Extract `processRouteId`, `processRouteName`, route parameters (subprocess/called route semantics).

- `shapetype="documentproperties"`  
  Extract `propertyId`, source `valueType` (`execution`, `track`, `process`, `definedparameter`, etc.) for YAML variable planning.

- `shapetype="catcherrors"`  
  Treat outgoing edges as branch points (`Try` and `Catch`).

- `shapetype="decision"` (if present in other processes)  
  Treat each branch edge as conditional route.

- `shapetype="stop"`  
  Terminal node.

---

## Flow Traversal Diagram (Algorithm View)

```mermaid
flowchart TD
  A[Parse XML Shapes/Dragpoints] --> B[Build Graph + Indexes]
  B --> C[Find Start Node]
  C --> D[DFS Node Visit]
  D --> E{Node Type}
  E -->|stop| F[Close Path]
  E -->|non-stop| G[Sort Outgoing Edges]
  G --> H[Recurse Each Edge]
  H --> I{Cycle?}
  I -->|yes| J[Annotate LOOP and return]
  I -->|no| D
```

---

## Validation Checklist

After implementing DFS, validate each process with:

1. Node count in graph equals XML shape count.
2. All `toShape` links resolve to existing shape IDs (except `unset`).
3. All terminal paths end in `stop` (or are explicitly reported as dangling).
4. Try/Catch branches are both present for `catcherrors` where expected.
5. Traversal output order is stable across repeated runs.

---

## Practical Notes

- Always normalize missing optional edge fields (`identifier`, `text`) to empty strings.
- Use shape `name` as unique key; it is stable within one process XML.
- Keep DFS pure and deterministic; avoid random ordering.
- Persist traversal result as intermediate artifact for debugging and regression tests.

---

## Recommended Single Strategy Statement

For Boomi process-to-Mule automation, use:

**Deterministic Branch-Aware DFS over a graph built from `shape` nodes and `dragpoint` edges, with explicit Try/Catch edge prioritization and cycle protection.**

