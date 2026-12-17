import test from 'node:test'
import assert from 'node:assert/strict'

import {
  collectValueOutputs,
  findInputIndexForOutput,
  isValueInput,
  isValueOutputType
} from '../../js/outputValuesLayout.js'

const linkInput = (name, type) => ({ name, type })
const widgetInput = (name, type) => ({
  name,
  type,
  widget: { name }
})

const output = (name, type) => ({ name, type })

test('collects the trailing outputs that mirror widget inputs', () => {
  const inputs = [
    linkInput('model', 'MODEL'),
    linkInput('clip', 'CLIP'),
    widgetInput('lora_name', 'COMBO'),
    widgetInput('strength_model', 'FLOAT'),
    widgetInput('strength_clip', 'FLOAT')
  ]
  const outputs = [
    output('MODEL', 'MODEL'),
    output('CLIP', 'CLIP'),
    output('lora_name', 'STRING,COMBO'),
    output('strength_model', 'FLOAT'),
    output('strength_clip', 'FLOAT')
  ]

  const pairs = collectValueOutputs(outputs, inputs)

  assert.deepEqual(
    pairs.map((pair) => pair.output.name),
    ['lora_name', 'strength_model', 'strength_clip']
  )
  assert.deepEqual(
    pairs.map((pair) => pair.inputIndex),
    [2, 3, 4]
  )
  assert.deepEqual(
    pairs.map((pair) => pair.outputIndex),
    [2, 3, 4]
  )
})

test('leaves nodes without value outputs alone', () => {
  const inputs = [linkInput('images', 'IMAGE')]
  const outputs = [output('IMAGE', 'IMAGE'), output('MASK', 'MASK')]

  assert.deepEqual(collectValueOutputs(outputs, inputs), [])
})

test('stops at the first regular output before the value outputs', () => {
  const inputs = [
    linkInput('positive', 'CONDITIONING'),
    linkInput('negative', 'CONDITIONING'),
    widgetInput('strength', 'FLOAT'),
    widgetInput('start_percent', 'FLOAT'),
    widgetInput('end_percent', 'FLOAT')
  ]
  const outputs = [
    output('positive', 'CONDITIONING'),
    output('negative', 'CONDITIONING'),
    output('strength', 'FLOAT'),
    output('start_percent', 'FLOAT'),
    output('end_percent', 'FLOAT')
  ]

  const pairs = collectValueOutputs(outputs, inputs)

  assert.deepEqual(
    pairs.map((pair) => pair.output.name),
    ['strength', 'start_percent', 'end_percent']
  )
})

test('claims the suffixed output when the name is taken by a regular output', () => {
  const inputs = [widgetInput('foo', 'STRING')]
  const outputs = [output('foo', 'STRING'), output('foo_2', 'STRING')]

  const pairs = collectValueOutputs(outputs, inputs)

  assert.deepEqual(
    pairs.map((pair) => pair.output.name),
    ['foo_2']
  )
  assert.equal(pairs[0].inputIndex, 0)
})

test('claims a lone output that mirrors a widget input', () => {
  const inputs = [widgetInput('foo', 'STRING')]
  const outputs = [output('foo', 'STRING')]

  assert.deepEqual(collectValueOutputs(outputs, inputs), [
    { output: outputs[0], outputIndex: 0, inputIndex: 0 }
  ])
})

test('matches inputs by name and by suffix', () => {
  const inputs = [widgetInput('lora_name', 'COMBO'), widgetInput('seed', 'INT')]

  assert.equal(findInputIndexForOutput(inputs, 'lora_name', new Set()), 0)
  assert.equal(findInputIndexForOutput(inputs, 'seed', new Set()), 1)
  assert.equal(findInputIndexForOutput(inputs, 'seed_2', new Set()), 1)
  assert.equal(findInputIndexForOutput(inputs, 'unknown', new Set()), -1)
})

test('treats primitives and combos as value inputs', () => {
  assert.equal(isValueInput(widgetInput('text', 'STRING')), true)
  assert.equal(isValueInput(widgetInput('amount', 'INT')), true)
  assert.equal(isValueInput(widgetInput('ratio', 'FLOAT')), true)
  assert.equal(isValueInput(widgetInput('enabled', 'BOOLEAN')), true)
  assert.equal(isValueInput(widgetInput('name', 'COMBO')), true)
  // forceInput: a socket without a widget, but still a primitive value.
  assert.equal(isValueInput(linkInput('text', 'STRING')), true)
  assert.equal(isValueInput(linkInput('model', 'MODEL')), false)
  assert.equal(isValueInput(linkInput('images', 'IMAGE')), false)
})

test('recognises value output types, including unions', () => {
  assert.equal(isValueOutputType('STRING'), true)
  assert.equal(isValueOutputType('STRING,COMBO'), true)
  assert.equal(isValueOutputType('INT,COMBO'), true)
  assert.equal(isValueOutputType('MODEL'), false)
  assert.equal(isValueOutputType('*'), false)
  assert.equal(isValueOutputType(undefined), false)
})

test('arrange hook moves value outputs to their input row', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const seenDuringArrange = []
  const measured = []
  const node = {
    pos: [100, 200],
    size: [300, 150],
    inputs: [
      linkInput('model', 'MODEL'),
      widgetInput('lora_name', 'COMBO'),
      widgetInput('strength', 'FLOAT')
    ],
    outputs: [
      output('MODEL', 'MODEL'),
      { name: 'lora_name', type: 'STRING,COMBO', pos: [291, 20] },
      { name: 'strength', type: 'FLOAT', pos: [291, 40] }
    ]
  }

  const original = function () {
    seenDuringArrange.push(this.outputs[1].pos, this.outputs[2].pos)
    // Litegraph aligns widget input slots with their widget row.
    this.inputs[1].pos = [10, 62]
    this.inputs[2].pos = [10, 82]
  }

  const hook = createArrangeHook(original, {
    getSlotHeight: () => 20,
    measure: (n, slot) => measured.push(slot)
  })

  const result = hook.call(node, 'ignored')

  assert.equal(result, undefined)
  // The value outputs are hidden from the layout pass ...
  assert.deepEqual(seenDuringArrange, [undefined, undefined])
  // ... and moved to their input rows afterwards.
  assert.deepEqual(node.outputs[1].pos, [291, 62])
  assert.deepEqual(node.outputs[2].pos, [291, 82])
  assert.deepEqual(measured, [node.outputs[1], node.outputs[2]])
})

test('arrange hook falls back to the input circle for link-only inputs', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [200, 100],
    inputs: [{ name: 'text', type: 'STRING' }],
    outputs: [{ name: 'text', type: 'STRING' }],
    getInputPos: () => [10, 42]
  }

  const hook = createArrangeHook(() => {}, { getSlotHeight: () => 20 })
  hook.call(node)

  assert.deepEqual(node.outputs[0].pos, [191, 42])
})

test('arrange hook leaves the result and arguments untouched', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [200, 100],
    inputs: [linkInput('model', 'MODEL')],
    outputs: [output('MODEL', 'MODEL')]
  }

  const original = function (value) {
    return value * 2
  }
  const hook = createArrangeHook(original)

  assert.equal(hook.call(node, 21), 42)
  assert.equal(node.outputs[0].pos, undefined)
})

test('moves regular outputs below value outputs that sit in the slot block', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [300, 200],
    // Four link-only ("bypass") inputs, no widgets.
    inputs: [
      { name: 'text1', type: 'STRING' },
      { name: 'text2', type: 'STRING' },
      { name: 'text3', type: 'STRING' },
      { name: 'text4', type: 'STRING' }
    ],
    outputs: [
      { name: 'STRING', type: 'STRING' },
      { name: 'text1', type: 'STRING' },
      { name: 'text2', type: 'STRING' },
      { name: 'text3', type: 'STRING' },
      { name: 'text4', type: 'STRING' }
    ],
    getInputPos: (index) => [10, (index + 0.7) * 20]
  }

  const measured = []
  const hook = createArrangeHook(() => {}, {
    getSlotHeight: () => 20,
    measure: (n, slot) => measured.push(slot)
  })

  hook.call(node)

  // The regular output moves below the four value circles (row 4 ends at 74).
  assert.deepEqual(node.outputs[0].pos, [291, 94])
  // The value outputs line up with their input circles.
  assert.deepEqual(node.outputs[1].pos, [291, 14])
  assert.deepEqual(node.outputs[4].pos, [291, 74])
  // The moved regular output keeps a rendered bounding box of its own.
  assert.ok(measured.includes(node.outputs[0]))
})

test('leaves regular outputs alone when the value outputs sit on widget rows', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [300, 200],
    inputs: [
      { name: 'model', type: 'MODEL' },
      { name: 'lora_name', type: 'COMBO', widget: { name: 'lora_name' } }
    ],
    outputs: [
      { name: 'MODEL', type: 'MODEL' },
      { name: 'lora_name', type: 'STRING,COMBO' }
    ]
  }

  const hook = createArrangeHook(() => {})
  hook.call(node)

  assert.equal(node.outputs[0].pos, undefined)
})

test('does not move a regular output whose position the node defined', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [300, 200],
    inputs: [{ name: 'text', type: 'STRING' }],
    outputs: [
      { name: 'STRING', type: 'STRING', pos: [291, 500] },
      { name: 'text', type: 'STRING' }
    ],
    getInputPos: () => [10, 14]
  }

  const hook = createArrangeHook(() => {})
  hook.call(node)

  assert.deepEqual(node.outputs[0].pos, [291, 500])
  assert.deepEqual(node.outputs[1].pos, [291, 14])
})

test('resets a regular output it moved when the value outputs disappear', async () => {
  const { createArrangeHook } = await import('../../js/outputValuesLayout.js')

  const node = {
    pos: [0, 0],
    size: [300, 200],
    inputs: [{ name: 'text', type: 'STRING' }],
    outputs: [
      { name: 'STRING', type: 'STRING' },
      { name: 'text', type: 'STRING' }
    ],
    getInputPos: () => [10, 14]
  }

  const hook = createArrangeHook(() => {})
  hook.call(node)
  assert.deepEqual(node.outputs[0].pos, [291, 34])

  // The backend no longer adds the value output (e.g. the node was disabled).
  node.outputs.pop()
  node.inputs.pop()
  hook.call(node)

  assert.equal(node.outputs[0].pos, undefined)
})

test('keeps the widget area stable across frames', async () => {
  const { createArrangeHook } = await import(
    '../../js/outputValuesLayout.js'
  )

  const node = {
    pos: [0, 0],
    size: [300, 200],
    inputs: [
      { name: 'text1', type: 'STRING' },
      { name: 'text2', type: 'STRING' },
      { name: 'text3', type: 'STRING' },
      { name: 'text4', type: 'STRING' }
    ],
    outputs: [
      { name: 'STRING', type: 'STRING' },
      { name: 'text1', type: 'STRING' },
      { name: 'text2', type: 'STRING' },
      { name: 'text3', type: 'STRING' },
      { name: 'text4', type: 'STRING' }
    ],
    getInputPos: (index) => [10, (index + 0.7) * 20]
  }

  // Simplified version of litegraph's slot measurement: outputs with a
  // position are measured there, the rest stack from the top.
  function measureOnly() {
    const stacked = this.outputs.filter((output) => !output.pos)
    let bottom = 0
    for (const output of this.outputs) {
      const y = output.pos
        ? output.pos[1]
        : (stacked.indexOf(output) + 0.7) * 20
      bottom = Math.max(bottom, y + 10)
    }
    for (const [index, input] of this.inputs.entries()) {
      if (!input.widget) bottom = Math.max(bottom, (index + 0.7) * 20 + 10)
    }
    this.widgetStart = bottom
  }

  const hook = createArrangeHook(measureOnly, { getSlotHeight: () => 20 })

  hook.call(node)
  const firstFrame = node.widgetStart
  hook.call(node)

  assert.equal(node.widgetStart, firstFrame)
  // Row 5: below the four value circles and above the widget rows.
  assert.equal(node.widgetStart, 104)
})
