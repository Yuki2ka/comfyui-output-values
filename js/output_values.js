/**
 * ComfyUI Output Values — socket layout.
 *
 * The backend half of this extension appends one output socket per widget
 * input to every node.  Litegraph stacks all output sockets at the top of the
 * node body, which puts the value sockets far away from the input they belong
 * to.  This extension moves every value output down to the row of its input,
 * so the circle sits next to the widget (or next to the input circle for
 * link-only inputs).
 *
 * The backend feature works without this file; it only improves the layout.
 */

import { app } from '../../scripts/app.js'
import { createArrangeHook } from './outputValuesLayout.js'

const EXTENSION_NAME = 'ComfyUI.OutputValues.Layout'
const ARRANGE_HOOK = Symbol('outputValuesArrangeHook')

/** Height of a slot row; used for the default output x offset. */
function slotHeight() {
  const litegraph = globalThis.LiteGraph
  return (litegraph && litegraph.NODE_SLOT_HEIGHT) || 20
}

/**
 * Keep the rendered circle in sync with the link position.
 *
 * ``NodeSlot.draw`` renders the circle from ``boundingRect``, which is
 * normally filled in by the node's own slot measurement during ``arrange``.
 * That measurement runs *before* the value outputs are moved, so it has to be
 * repeated here.
 */
function measureOutput(node, output) {
  const index = node.outputs?.indexOf(output) ?? -1
  if (index !== -1 && typeof node._measureSlot === 'function') {
    node._measureSlot(output, index, false)
    return
  }

  const height = slotHeight()
  const rect = output.boundingRect
  if (!rect || !output.pos) return
  rect[0] = node.pos[0] + output.pos[0] - height * 0.5
  rect[1] = node.pos[1] + output.pos[1] - height * 0.5
  rect[2] = height
  rect[3] = height
}

function installArrangeHook(nodeType) {
  const proto = nodeType && nodeType.prototype
  if (!proto || proto[ARRANGE_HOOK]) return

  const original = proto.arrange
  if (typeof original !== 'function') return

  Object.defineProperty(proto, ARRANGE_HOOK, { value: true })
  proto.arrange = createArrangeHook(original, {
    getSlotHeight: slotHeight,
    measure: measureOutput
  })
}

/** Cheap check: does this node definition contain any mirrored value output? */
function nodeHasValueOutputs(nodeData) {
  const input = nodeData && nodeData.input
  const outputNames = nodeData && nodeData.output_name
  if (!input || !Array.isArray(outputNames)) return false

  const inputNames = new Set()
  for (const section of ['required', 'optional']) {
    const specs = input[section]
    if (!specs) continue
    for (const name of Object.keys(specs)) inputNames.add(name)
  }
  if (!inputNames.size) return false

  return outputNames.some((name) => {
    if (typeof name !== 'string') return false
    if (inputNames.has(name)) return true
    const match = /^(.*)_(\d+)$/.exec(name)
    return Boolean(match && inputNames.has(match[1]))
  })
}

app.registerExtension({
  name: EXTENSION_NAME,
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeHasValueOutputs(nodeData)) installArrangeHook(nodeType)
  }
})
