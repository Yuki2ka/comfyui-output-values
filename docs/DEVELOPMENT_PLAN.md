# Development plan — ComfyUI Output Values

## 1. Goal

ComfyUI nodes show input sockets (circles) on the left of the node panel. The
request is to add matching output sockets on the right so that **every value a
node receives can also be sent elsewhere**.

Concrete example from the request:

> We load `lora abc.safetensors` and want to have this as the file name of the
> output image. For this we connect the output name from the LoRA loader to
> Save Image.

The deliverable is a ComfyUI **custom node** (preferred) rather than a fork of
ComfyUI. It must work for core nodes as well as for custom nodes.

## 2. Investigation

### 2.1 How ComfyUI declares and executes node sockets

A node has two independent halves:

| Half | Legacy ("V1") nodes | V3 (`comfy_api`) nodes |
| ---- | ------------------- | ---------------------- |
| Socket declaration sent to the frontend | `RETURN_TYPES`, `RETURN_NAMES`, `OUTPUT_IS_LIST`, `OUTPUT_TOOLTIPS` | `GET_NODE_INFO_V1()` (rebuilt from `io.Schema.outputs` on every call) |
| Values produced at execution time | the tuple returned by the method named `FUNCTION` | the `args` of the `io.NodeOutput` returned by `execute()` |
| Registration | `NODE_CLASS_MAPPINGS` | `comfy_entrypoint` → `NODE_CLASS_MAPPINGS` |

`server.node_info()` serialises the declaration into `GET /object_info`, and
the frontend creates one socket per entry:

```ts
// frontend: src/services/litegraphService.ts
function addOutputs(node: LGraphNode, outputs: OutputSpec[]) {
  for (const output of outputs) {
    node.addOutput(output.name, output.type, ...)
  }
}
```

At execution time a link is just `[node_id, slot_index]`, and
`execution.get_output_data()` stores the node's return value. A downstream node
reads `outputs[node_id][slot_index]`.

**Conclusion:** adding an output only requires appending to the declaration and
appending the corresponding value to the return value, in the same order. No
frontend code is involved.

### 2.2 The frontend already accepts widget inputs as sockets

In current frontends (checked against `Comfy-Org/ComfyUI_frontend` 1.62) every
widget input also has an input socket:

```ts
// src/services/litegraphService.ts
if (!widget.options.socketless) {
  node.addInput(inputName, inputSpec.type, {
    widget: { name: inputName, ... },
  })
}
```

`convertWidgetToInput` is deprecated with the message *"Widget to socket
conversion is no longer necessary, as they co-exist now."* This means the
target side of the requested connection (for example `SaveImage.filename_prefix`)
already accepts a link. Only the source side is missing.

Older frontends still require **Convert Widget to Input** on the target widget;
this is documented in the README.

### 2.3 Combo inputs

A combo input is declared as a list of options (V1) or as `"COMBO"` with an
`options` list (V3). The frontend renders it as a `COMBO` socket; the backend
compares the linked output type with the target input type using
`comfy_execution.validation.validate_node_input`.

A plain `STRING` output can feed a `STRING` input but not a combo input. A
`COMBO` output can feed a combo input but not a `STRING` input. To support both
(in particular `lora_name` → `filename_prefix`), combo values are exposed as a
**union type** `"STRING,COMBO"`:

* The frontend splits union types on `,` (`LiteGraph.isValidConnection`), so the
  socket can be connected to both.
* The backend also splits union types. For V1 combo inputs — where the input
  type is the option *list* rather than the string `"COMBO"` — a small `str`
  subclass (`ComboValue`) reports equality with any list, so those links
  validate as well.

Verified against `comfy_execution.validation.validate_node_input`:

| Output type          | Target `STRING` | Target V3 `COMBO` | Target V1 combo list | Target `INT` |
| -------------------- | --------------- | ----------------- | -------------------- | ------------ |
| `STRING,COMBO`       | ✓               | ✓                 | ✓                    | ✗            |
| `INT,COMBO`          | ✗               | ✓                 | ✓                    | ✓            |

### 2.4 V3 nodes need two patch points

`GET_SCHEMA()` re-runs `define_schema()` on every call and rebuilds the
`GET_NODE_INFO_V1()` payload from `Schema.outputs`. Mutating that list is
therefore not reliable. Instead:

* `GET_NODE_INFO_V1()` is wrapped to append the extra outputs to the payload it
  produces, and
* `_RETURN_TYPES`, `_RETURN_NAMES`, `_OUTPUT_IS_LIST`, `_OUTPUT_TOOLTIPS` are
  extended for execution and validation.

`EXECUTE_NORMALIZED` / `EXECUTE_NORMALIZED_ASYNC` are wrapped to append the
input values to the `io.NodeOutput` result. The wrapper works with the class
clone that ComfyUI creates for V3 execution (`PREPARE_CLASS_CLONE` +
`make_locked_method_func`), because the clone copies the patched class
dictionary.

### 2.5 Can this be a custom node?

Yes. A custom node package can:

* iterate `nodes.NODE_CLASS_MAPPINGS` at import time and patch every class,
* wrap `nodes.load_custom_node` so that custom nodes imported later are patched
  as well, and
* keep `NODE_CLASS_MAPPINGS = {}` so that ComfyUI treats the package as a
  custom node.

No ComfyUI source changes are needed.

### 2.6 Output socket layout

The backend can add sockets, but it cannot decide where the frontend draws
them.  Litegraph stacks all output sockets at the top of the node body
(`calculateOutputSlotPos`), which places the value sockets far away from the
inputs they mirror.

The frontend does, however, support an explicit per-slot position: both input
and output slots accept a `pos` property in node-local coordinates, and
`calculateOutputSlotPos` returns it unchanged when present.  The same
mechanism is used by the frontend itself to align widget-backed *input* slots
with their widget row (`_arrangeWidgetInputSlots`).

The bundled JavaScript extension therefore wraps `LGraphNode.arrange()`:

1. clear the position of the trailing value outputs, so the widget layout is
   computed exactly as without the extension (otherwise the value outputs
   would push the widgets down a little further on every frame);
2. run the original `arrange()`, which lays out the widgets and positions the
   widget input slots;
3. move each value output to the vertical centre of its input — the widget row
   for widget inputs, the input circle for link-only inputs — and re-measure
   the slot so the drawn circle and the link endpoint agree.

The value outputs are identified without any extra backend metadata: they are
the contiguous tail of `outputs` whose names are derived from input names
(`name`, or `name_2`, `name_3`, … when the name was already taken).  Regular
outputs that merely share a name with an input are not touched.

A value output that mirrors a **plain** (non-widget) input sits in the slot
block, on the same row as the node's own outputs.  The regular outputs are
therefore moved below those value outputs (still above the widget rows), so
the two columns do not overlap.  Regular outputs whose position the node
defines itself are left alone.

### 2.7 Nodes 2.0 (Vue renderer)

The Vue node renderer ignores `slot.pos`: it renders outputs as a DOM column
at the top of the body and derives link endpoints from `layoutVueNodeBody`,
which only stacks outputs.  Both the dots and the anchors have to change
together, and neither is reachable from a custom-node extension, so this
cannot be fixed from the custom node.

`docs/upstream/vue-nodes-mirrored-output-rows.patch` is the corresponding
change for ComfyUI_frontend: body rows can carry an `output` index, an output
that mirrors a widget input is rendered on that widget's row, and the slot
block orders outputs so that an output mirroring a plain input sits on its
input's row (regular outputs below).  The patch is based on frontend v1.62.3
and passes the Vue-node test suite (127 files / 1762 tests).

## 3. Alternatives considered

### A. Fork ComfyUI / patch the core (rejected)

Editing `server.node_info` and `execution.py` would work but forces users to
run a fork, breaks on every upstream update, and cannot be distributed through
the custom node ecosystem.

### B. Frontend-only extension (rejected)

A JavaScript extension could add sockets in `beforeRegisterNodeDef`, but the
backend would still not produce the values. The frontend would show sockets
that fail at execution time.

### C. Frontend extension + generated backend nodes (rejected)

Generate a "getter" node per node type that reads the original node's inputs.
This requires the getter node to be wired to the original node's inputs, which
is not possible without changing how prompts are built, and it would add
thousands of generated node types.

### D. Pure Python custom node that patches declarations + return values (chosen)

Small, uses only public ComfyUI behaviour, works for core and custom nodes,
and requires no frontend changes.

## 4. Architecture

```
__init__.py                  ComfyUI entry point: NODE_CLASS_MAPPINGS + bootstrap
js/
├── output_values.js         socket layout extension (arrange() wrapper)
└── outputValuesLayout.js    pure helpers that pair value outputs with inputs
output_values/
├── config.py                output_values.json + environment variables
├── patcher.py               V1 patcher, V3 patcher, patch_all, late-load hook
├── types.py                 ComboValue union socket type
└── __init__.py              public API
tests/
├── fakes.py                 lightweight V1 and V3 node doubles
├── test_patcher_v1.py       declaration + execution contract for V1
├── test_patcher_v3.py       declaration + execution contract for V3
├── test_late_load.py        patch_all + late custom-node loading
├── test_config.py           configuration loading
├── test_types.py            ComboValue behaviour
├── test_entrypoint.py       the ComfyUI entry point
├── js/layout.test.mjs       value-output/input pairing (Node)
└── test_integration_comfyui.py  runs against a real ComfyUI when available
```

### Patch algorithm

For each registered node class `cls`:

1. Read `cls.INPUT_TYPES()` and collect every input whose type is a primitive
   widget or a combo. Skip hidden inputs, link-only types and `rawLink` inputs.
2. Append one `(name, type)` pair per collected input:
   * V1: `RETURN_TYPES`, `RETURN_NAMES`, and optionally `OUTPUT_IS_LIST` /
     `OUTPUT_TOOLTIPS`.
   * V3: `_RETURN_TYPES`, `_RETURN_NAMES`, `_OUTPUT_IS_LIST`,
     `_OUTPUT_TOOLTIPS`, plus the `GET_NODE_INFO_V1()` payload.
3. Wrap the node function so that `kwargs[input_name]` is appended to each
   result. Handle async functions, static/class methods, `dict` results and
   `ExecutionBlocker`.
4. Mark the class as patched (idempotency, including subclasses).

### Ordering

Custom node folders are loaded alphabetically. This package sorts as
`comfyui-output-values`, so anything after it is imported later. The
`load_custom_node` wrapper closes that gap.

## 5. Implementation phases

| Phase | Status | Contents |
| ----- | ------ | -------- |
| 1. Investigation | done | socket declaration vs. execution, V1/V3 differences, combo handling, frontend socket creation |
| 2. V1 patcher | done | declaration + function wrapping, async/static/class methods, dict/blocker results, `INPUT_IS_LIST` |
| 3. V3 patcher | done | schema-derived attributes, `GET_NODE_INFO_V1`, `EXECUTE_NORMALIZED(_ASYNC)`, class clones |
| 4. Bootstrap & late loading | done | `NODE_CLASS_MAPPINGS`, `load_custom_node` hook, logging |
| 5. Configuration | done | `output_values.json`, environment variables, include/exclude/type filters |
| 6. Tests | done | fakes for both APIs, contract tests, optional real-ComfyUI integration test |
| 7. Documentation | done | README, development plan, API-format example |
| 8. Socket layout | done | JavaScript extension that aligns each value output with its input row |
| 9. Nodes 2.0 | patch ready | upstream ComfyUI_frontend patch in `docs/upstream/` |

## 6. Risks and mitigations

| Risk | Mitigation |
| ---- | ---------- |
| A node's `INPUT_TYPES()` raises or returns unexpected data | Each class is patched inside `try/except`; failures are logged and the node is skipped |
| A node returns fewer values than it declares | Pre-existing node bug; the patch appends after whatever the node returns and does not make it worse |
| A node's input names change between startup and execution | Not known to happen; the value is read from `kwargs` by name |
| Patching breaks a node's own introspection | Only additive changes are made; original outputs and names are preserved |
| V3 `GET_SCHEMA()` rebuilds the payload | `GET_NODE_INFO_V1` is wrapped instead of relying on schema mutation |
| Subclass of a patched node is registered separately | Wrappers are detected and the original descriptor is reused; each class gets its own wrapper |
| Late-loaded custom nodes | `nodes.load_custom_node` wrapper patches new registrations |
| User disables the extension after saving a workflow | Documented: links to the extra outputs become invalid without the extension |

## 7. Testing strategy

* **Unit tests with fakes** — the V1 and V3 contracts are reproduced with
  lightweight classes, so the suite runs in a plain checkout.
* **Layout tests** — the JavaScript name matching (which trailing outputs are
  value outputs, and which input each one belongs to) is covered by
  `tests/js/layout.test.mjs`, runnable with `node --test`.
* **Contract tests** — the `/object_info`-shaped payload is checked for
  consistent lengths and JSON serialisability, and the union socket type is
  checked against a replica of `LiteGraph.isValidConnection`.
* **Backend validation** — `ComboValue` is checked against the real
  `comfy_execution.validation.validate_node_input` when ComfyUI is importable.
* **Integration test** — a real `io.ComfyNode` is patched and executed when
  ComfyUI is importable; otherwise the test is skipped.
* **Manual test plan** — see the README usage section (LoRA loader →
  Save Image, image name propagation, seed routing).

## 8. Roadmap

1. **Per-node toggles** — a small frontend extension could add a context-menu
   entry to hide the extra outputs of a node without disabling the feature
   globally.
2. **Visual distinction** — colour or badge the value sockets so they are
   easier to tell apart from regular outputs.
3. **Settings panel** — expose `enabled`, `include`, `exclude` and `types` in
   the ComfyUI settings dialog instead of a JSON file.
4. **Selective exposure** — allow exposing only selected inputs per node.
5. **Workflow templates** — ship example workflows for common patterns
   (LoRA file name → output file name, seed → caption, sampler settings →
   metadata).
6. **Registry publication** — publish the package to the ComfyUI registry once
   the feature set is stable.
