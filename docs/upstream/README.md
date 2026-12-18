# Upstream patch — mirrored outputs in Vue nodes (Nodes 2.0)

The classic (1.0) canvas renderer positions a socket from `slot.pos`, which is
why the bundled `js/` extension can align the value outputs with their inputs.
The Vue node renderer ("Nodes 2.0") does not: it renders outputs as a DOM
column at the top of the node body and derives every link endpoint from the
body layout, which only knows how to stack outputs. `slot.pos` is ignored
there, so no custom-node extension can fix the layout from the outside.

`vue-nodes-mirrored-output-rows.patch` is a change for
[Comfy-Org/ComfyUI_frontend](https://github.com/Comfy-Org/ComfyUI_frontend)
that adds the missing layout rule.

## What the patch does

- `layoutVueNodeBody` rows can carry an `output` index, and the layout emits an
  output anchor on that row (right edge, vertically centred).
- `WidgetGrid` attaches an output to a widget row when the output mirrors the
  row's input, renders the dot in that row, and reports the output anchor.
- `NodeSlots` leaves those outputs out of the top column and orders the
  remaining ones so that an output mirroring a *plain* (link-only) input sits
  on that input's row, with the node's regular outputs below them.

An output "mirrors" an input when its name is the input name, optionally
followed by a numeric suffix (`_2`, `_3`, …) that is used when the name was
already taken by a regular output. Only such trailing outputs are affected.

The patch is based on frontend `v1.62.3`.

## Applying it

```bash
git clone https://github.com/Comfy-Org/ComfyUI_frontend.git
cd ComfyUI_frontend
git checkout v1.62.3
git apply /path/to/vue-nodes-mirrored-output-rows.patch
pnpm install --frozen-lockfile
pnpm vitest run \
  src/renderer/extensions/vueNodes/layout/vueNodeBodyLayout.test.ts \
  src/renderer/extensions/vueNodes/utils/mirroredOutputs.test.ts \
  src/renderer/extensions/vueNodes/components/NodeSlots.test.ts \
  src/renderer/extensions/vueNodes/components/WidgetGrid.test.ts
```

All 127 Vue-node test files (1762 tests) passed with the patch applied, and
the touched files type-check and lint cleanly.

## Suggested PR description

> **feat(vue-nodes): anchor mirrored outputs on their input rows**
>
> Node extensions can append one output per input to echo the value the node
> received. In the Vue node renderer those outputs were always stacked in the
> slot block at the top of the node, far away from the input they mirror.
>
> Outputs named after an input are now:
>
> - anchored and rendered on the widget row when they mirror a widget input;
> - ordered before the node's regular outputs in the slot block when they
>   mirror a plain (link-only) input, so they line up with the input circles.
>
> The mapping is name based: an output mirrors an input when its name is the
> input name, optionally followed by a numeric suffix introduced when the name
> was already taken by a regular output. Only such trailing outputs are
> affected; regular outputs keep their position.
>
> **Test plan:** `pnpm vitest run src/renderer/extensions/vueNodes` (127 files,
> 1762 tests), focused type-check of the touched files, ESLint.

## Why not fix it from the custom node?

The Vue body layout (`layoutVueNodeBody`) is computed from `slotItems` /
`widgetItems` provided by `NodeSlots.vue` and `WidgetGrid.vue`, and the link
endpoints come from the resulting anchors. Both the DOM dots and the anchors
have to change together, and neither the components nor the layout store are
reachable from a custom-node extension. A runtime monkey-patch of the layout
store would move the link endpoints but not the rendered dots, and would break
on every frontend update.
