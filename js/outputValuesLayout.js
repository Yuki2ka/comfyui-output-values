/**
 * Layout helpers for ComfyUI Output Values.
 *
 * The backend appends one output socket per widget input to every node, in
 * input order, naming each socket after the input it mirrors (a numeric
 * suffix is added when the name is already taken by a regular output).
 *
 * These helpers identify that contiguous tail of "value outputs", pair each
 * one with the input it came from, and move it to the row of that input.
 * They are free of DOM/litegraph dependencies so they can be unit-tested with
 * Node; the browser glue lives in ``output_values.js``.
 */

/** Socket types that can carry a widget value. */
const VALUE_TYPES = new Set(['STRING', 'INT', 'FLOAT', 'BOOLEAN', 'COMBO'])

/** Matches the ``_2``, ``_3`` ... suffix used to disambiguate output names. */
const SUFFIX_PATTERN = /^(.*)_(\d+)$/

/**
 * Whether a socket type can carry a widget value.
 * Union types such as ``STRING,COMBO`` are accepted.
 */
export function isValueInputType(type) {
  if (typeof type !== 'string') return false
  return type.split(',').some((part) => VALUE_TYPES.has(part.trim()))
}

/**
 * Whether an input slot can be echoed as a value output.
 *
 * Widget inputs always qualify.  Link-only inputs qualify when their type is
 * a primitive or a combo, which is the case for ``forceInput`` inputs: those
 * have an input circle but no widget.
 */
export function isValueInput(input) {
  if (!input) return false
  if (input.widget) return true
  if (Array.isArray(input.type)) return true
  return isValueInputType(input.type)
}

/** Whether an output slot type looks like an echoed value. */
export function isValueOutputType(type) {
  return isValueInputType(type)
}

/**
 * Find the input slot that an output name was derived from.
 *
 * @param {Array<{name?: string, type?: unknown, widget?: unknown}>} inputs
 * @param {string} outputName
 * @param {Set<number>} usedInputs input indices already claimed by another output
 * @returns {number} the input index, or ``-1``
 */
export function findInputIndexForOutput(inputs, outputName, usedInputs) {
  if (typeof outputName !== 'string' || !Array.isArray(inputs)) return -1

  for (let index = 0; index < inputs.length; index++) {
    if (usedInputs.has(index)) continue
    const input = inputs[index]
    if (input && input.name === outputName && isValueInput(input)) return index
  }

  const match = SUFFIX_PATTERN.exec(outputName)
  if (!match) return -1

  for (let index = 0; index < inputs.length; index++) {
    if (usedInputs.has(index)) continue
    const input = inputs[index]
    if (input && input.name === match[1] && isValueInput(input)) return index
  }
  return -1
}

/**
 * Pair the trailing value outputs of a node with their inputs.
 *
 * Value outputs are always appended at the end of ``outputs``, so this walks
 * backwards from the last output and stops at the first output that is not a
 * mirrored value.  Regular outputs are therefore never touched, even when one
 * of them happens to share a name with an input.
 *
 * @returns {Array<{output: object, outputIndex: number, inputIndex: number}>}
 */
export function collectValueOutputs(outputs, inputs) {
  const pairs = []
  if (!Array.isArray(outputs) || !Array.isArray(inputs)) return pairs

  const usedInputs = new Set()
  for (let outputIndex = outputs.length - 1; outputIndex >= 0; outputIndex--) {
    const output = outputs[outputIndex]
    if (!output || !isValueOutputType(output.type)) break

    const inputIndex = findInputIndexForOutput(inputs, output.name, usedInputs)
    if (inputIndex === -1) break

    usedInputs.add(inputIndex)
    pairs.unshift({ output, outputIndex, inputIndex })
  }
  return pairs
}

/**
 * Vertical centre of an input slot in node-local coordinates.
 *
 * Widget inputs get their position from the widget row they belong to; plain
 * inputs are positioned by litegraph itself.
 */
function inputCenterY(node, inputIndex) {
  const input = node.inputs?.[inputIndex]
  if (!input) return undefined
  if (input.pos) return input.pos[1]
  if (typeof node.getInputPos !== 'function') return undefined
  const pos = node.getInputPos(inputIndex)
  return pos ? pos[1] - node.pos[1] : undefined
}

/** Move every value output to the row of its input. */
function positionValueOutputs(node, pairs, height, measure) {
  if (!node.outputs || !node.size) return

  // Same x as every regular output socket: centred on the right border.
  const x = node.size[0] + 1 - height * 0.5

  for (const { output, inputIndex } of pairs) {
    const y = inputCenterY(node, inputIndex)
    if (!Number.isFinite(y)) continue
    output.pos = [x, y]
    measure(node, output)
  }
}

/** Regular outputs whose position this module owns (and may therefore reset). */
const repositionedOutputs = new WeakSet()

/**
 * Build a drop-in replacement for ``LGraphNode.arrange()`` that positions the
 * value outputs after litegraph has laid out the widgets.
 *
 * ``arrange()`` first measures all slots to decide where the widget area
 * starts.  If the value outputs were already sitting on widget rows at that
 * point they would push the widgets down on every frame, so their position is
 * cleared for the measurement and restored afterwards.
 *
 * A value output that mirrors a *plain* (non-widget) input sits in the slot
 * block, on the same row as the node's own outputs.  Those regular outputs are
 * moved below the value outputs so that the two columns do not overlap; they
 * end up after the value circles and before the widget rows.
 *
 * @param {Function} original the node's ``arrange`` method
 * @param {{getSlotHeight?: Function, measure?: Function}} [options]
 *   ``getSlotHeight`` returns the slot row height, ``measure(node, output)``
 *   refreshes the slot's rendered bounding box.
 * @returns {Function} the wrapped ``arrange`` method
 */
export function createArrangeHook(original, options = {}) {
  if (typeof original !== 'function') {
    throw new TypeError('createArrangeHook expects a function')
  }

  const getSlotHeight = options.getSlotHeight || (() => 20)
  const measure = options.measure || (() => {})

  return function arrangeWithValueOutputs(...args) {
    const node = this
    const pairs = collectValueOutputs(node.outputs, node.inputs)

    const pairOutputs = new Set(pairs.map((pair) => pair.output))
    const regularOutputs = (node.outputs || []).filter(
      (output) => output && !pairOutputs.has(output)
    )

    // Rows of the value outputs that live in the slot block (i.e. the ones
    // mirroring a plain input rather than a widget).
    const slotBlockRows = pairs
      .filter((pair) => !node.inputs?.[pair.inputIndex]?.widget)
      .map((pair) => inputCenterY(node, pair.inputIndex))
      .filter((y) => Number.isFinite(y))

    // Never touch an output whose position the node itself defined.
    const movableOutputs = regularOutputs.filter(
      (output) => !output.pos || repositionedOutputs.has(output)
    )

    if (slotBlockRows.length && movableOutputs.length && node.size) {
      const height = getSlotHeight()
      const x = node.size[0] + 1 - height * 0.5
      const firstRow = Math.max(...slotBlockRows) + height

      movableOutputs.forEach((output, index) => {
        output.pos = [x, firstRow + index * height]
        repositionedOutputs.add(output)
        measure(node, output)
      })
    } else {
      for (const output of movableOutputs) {
        if (!repositionedOutputs.has(output)) continue
        output.pos = undefined
        repositionedOutputs.delete(output)
      }
    }

    if (pairs.length) {
      for (const { output } of pairs) {
        if (output.pos) output.pos = undefined
      }
    }

    const result = original.apply(this, args)

    if (pairs.length) {
      positionValueOutputs(this, pairs, getSlotHeight(), measure)
    }
    return result
  }
}
