# ComfyUI Output Values

**Give every ComfyUI node an output socket for every value it receives.**

ComfyUI nodes show circles (sockets) on the **left** for their inputs. This
custom node adds matching circles on the **right**: one output per widget
input, carrying the value that the node received on that input.

```
                     ┌────────────────────────┐
        model ───────►│  model                 │
        clip ────────►│  clip                  │
                     │       Load LoRA        │
                     │  lora_name  abc.safet. │──────► lora_name        ← new
                     │  strength_model  1.0   │──────► strength_model   ← new
                     │  strength_clip  1.0    │──────► strength_clip    ← new
                     └────────────────────────┘
```

Each new circle sits on the row of the input it mirrors, on the right-hand
side of the panel.

The example from the feature request: load `abc.safetensors` with *Load LoRA*
and use that file name as the output file name of *Save Image*. Connect the
`lora_name` output of the LoRA loader to the `filename_prefix` input of
*Save Image* — the saved file becomes `abc.safetensors_00001_.png`.

## Why this works

ComfyUI already has everything needed:

* The frontend builds a node's sockets from the `GET /object_info` response.
  Each entry in `output` / `output_name` becomes one circle on the right.
* The backend resolves a link `[node_id, slot]` by indexing the tuple returned
  by the node's `FUNCTION` (`RETURN_TYPES` describes that tuple).

So a custom node can add an output to *any* node — including core nodes — by
appending to both sides in the same order:

1. append the socket type to `RETURN_TYPES` (legacy nodes) or to the V3
   schema-derived attributes and `GET_NODE_INFO_V1()` payload (`comfy_api`
   nodes), and
2. append the corresponding input value to the node's return value.

No ComfyUI source modification is required. The extra sockets appear
automatically because the frontend reads them from `/object_info`; a small
JavaScript extension (included) only positions them next to their inputs.

## Installation

Clone this repository into ComfyUI's `custom_nodes` directory:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/Yuki2ka/comfyui-output-values.git
```

Restart ComfyUI. Every node that has at least one widget input now shows the
extra output sockets on its right side.

Requirements: ComfyUI (any recent version; both the legacy "V1" node API and
the newer `comfy_api` "V3" node API are supported). No Python dependencies
beyond ComfyUI itself.

## Usage

1. Add a node, for example **Load LoRA**.
2. Look at the right side of the node: next to each widget row there is a new
   socket named after that input — `lora_name`, `strength_model`,
   `strength_clip`.
3. Drag a link from the `lora_name` socket to the `filename_prefix` input of
   **Save Image**.

On current ComfyUI frontends every widget also has an input socket, so the
link can be dropped directly on the widget. On older frontends, right-click
the target widget and choose **Convert Widget to Input** first.

### Example (API format)

```json
{
  "1": { "class_type": "LoadImage", "inputs": { "image": "example.png" } },
  "2": {
    "class_type": "SaveImage",
    "inputs": {
      "images": ["1", 0],
      "filename_prefix": ["1", 2]
    }
  }
}
```

`LoadImage` has two regular outputs (`IMAGE`, `MASK`), so its `image` value is
output slot `2`. The saved file is named after the loaded image.

## What gets an output?

Every input whose value is a primitive widget:

| Input type                | Output type      | Connects to                       |
| ------------------------- | ---------------- | --------------------------------- |
| `STRING`                  | `STRING`         | STRING inputs                     |
| `INT`                     | `INT`            | INT inputs                        |
| `FLOAT`                   | `FLOAT`          | FLOAT inputs                      |
| `BOOLEAN`                 | `BOOLEAN`        | BOOLEAN inputs                    |
| combo (dropdown)          | `STRING,COMBO`   | STRING **and** combo inputs       |
| numeric combo             | `INT,COMBO` / `FLOAT,COMBO` | INT/FLOAT and combo inputs |
| `MODEL`, `CLIP`, `IMAGE`, … | —              | already outputs; not duplicated   |

Combo inputs get a union type so the same socket can feed a plain `STRING`
input (such as `filename_prefix`) *and* another node's combo input.

Outputs are appended in input order, after the node's regular outputs. If an
input name collides with an existing output name, a numeric suffix is added
(`name_2`, `name_3`, …).

## Socket layout

By default Litegraph stacks all output sockets at the top of the node body,
which puts the value sockets far away from the inputs they belong to. The
included JavaScript extension moves every value output to the row of its
input:

* for a widget input, the circle is vertically centred on the widget;
* for a link-only input (`forceInput`), the circle is centred on the input
  circle.

The extension is loaded automatically from the `js/` folder. It does not
change which sockets exist — disabling it (or deleting the folder) only
restores the default top-aligned layout.

When a node has link-only inputs (for example four `STRING` inputs that bypass
a widget), their value circles sit in the slot block on the same rows as the
input circles. The node's regular outputs would then be drawn on top of the
first of those circles, so the extension moves the regular outputs below the
value circles — after the "bypass" circles and before the widget rows.

### Nodes 2.0 (Vue nodes)

The Vue node renderer ignores `slot.pos` and computes every socket position
from its own body layout, so the alignment above only applies to the classic
canvas. `docs/upstream/` contains a ready-to-submit patch for
`ComfyUI_frontend` that teaches the Vue renderer the same rule (value outputs
on their input row, regular outputs after them). Until that change lands
upstream, Nodes 2.0 keeps the sockets in the default top-right column — the
values still work, only the layout is not row-aligned.

The patch changes the frontend *source*, so it cannot be applied inside a
ComfyUI installation (which only ships the compiled bundle). To try it on a
live system, run the patched frontend from source with
`docs/upstream/try-live.ps1` (or build it once and pass `--front-end-root`).

## Configuration

Create `output_values.json` next to the custom node's `__init__.py`:

```json
{
  "enabled": true,
  "include": [],
  "exclude": ["Note"],
  "types": ["STRING", "INT", "FLOAT", "BOOLEAN", "COMBO"]
}
```

| Key       | Meaning                                                       |
| --------- | ------------------------------------------------------------- |
| `enabled` | Master switch (`false` disables the patch completely).         |
| `include` | If non-empty, only these node class names get value outputs.  |
| `exclude` | These node class names are left untouched.                    |
| `types`   | Which widget types are exposed.                               |

Environment variables override the file:

| Variable                          | Meaning                                      |
| --------------------------------- | -------------------------------------------- |
| `COMFYUI_OUTPUT_VALUES_ENABLED`   | `1` / `0`                                    |
| `COMFYUI_OUTPUT_VALUES_INCLUDE`   | Comma separated node class names             |
| `COMFYUI_OUTPUT_VALUES_EXCLUDE`   | Comma separated node class names             |
| `COMFYUI_OUTPUT_VALUES_TYPES`     | Comma separated socket types                 |

## How it works

```
├── __init__.py          ComfyUI entry point (NODE_CLASS_MAPPINGS, WEB_DIRECTORY)
├── js/
│   ├── output_values.js       socket layout extension
│   └── outputValuesLayout.js  pure name-matching helpers
└── output_values/
    ├── __init__.py      public API
    ├── config.py        output_values.json + environment variables
    ├── patcher.py       the actual patching logic
    └── types.py         ComboValue (a union socket type)
```

`patcher.py` handles both node APIs:

* **Legacy (V1) nodes** — `RETURN_TYPES`, `RETURN_NAMES`, `OUTPUT_IS_LIST`,
  `OUTPUT_TOOLTIPS` are extended and the method named by `FUNCTION` is wrapped
  so that the input values are appended to its return value. Async functions,
  `staticmethod`/`classmethod` functions, `dict` results and
  `ExecutionBlocker` results are all handled.
* **V3 (`comfy_api`) nodes** — `GET_SCHEMA()` materialises `_RETURN_TYPES`,
  `_RETURN_NAMES`, `_OUTPUT_IS_LIST` and `_OUTPUT_TOOLTIPS`; those are extended
  and `GET_NODE_INFO_V1()` / `EXECUTE_NORMALIZED` are wrapped. The V3 schema
  itself is left untouched.
* **Custom nodes loaded later** — ComfyUI loads custom node folders
  alphabetically, so `nodes.load_custom_node` is wrapped to patch anything
  that is imported after this extension.

The implementation never imports `comfy_api.latest`, so it keeps working on
installations where the V3 API is unavailable.

## Limitations

* The extra outputs are read-only echoes of the node's inputs; they do not
  change how the node executes.
* Nodes without widget inputs (pure link routers such as `Reroute`) get no
  extra outputs.
* A node whose `INPUT_TYPES()` changes its input names between server start and
  execution could misalign the appended values; this is not something any
  known node does.
* If a workflow that uses the extra outputs is opened without this custom node
  installed, those links are invalid (ComfyUI will report missing outputs).
* Combos are typed as unions. Connecting a combo output to a combo input with
  different options is allowed by the frontend and by the backend (the value is
  passed through unchanged), even though the option lists differ.

## Development

```bash
python -m pytest
node --test tests/js/layout.test.mjs
```

The Python test-suite uses lightweight fakes for both node APIs, so it runs
without a ComfyUI installation. `tests/test_integration_comfyui.py`
additionally runs against a real ComfyUI checkout when one is importable.

See [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md) for the investigation
that led to this design, the alternatives that were considered, and the
roadmap.

## License

MIT — see [LICENSE](LICENSE).
