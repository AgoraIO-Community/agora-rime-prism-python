import { expect, test } from 'bun:test'

import { describeMetric, formatMetricName } from './metric-labels'

test('ttfb is labelled TTFB and never as latency', () => {
  const label = describeMetric({ name: 'ttfb', value: 418.6 })
  expect(label.text).toBe('TTFB 419ms')
  expect(label.text).not.toMatch(/latency/i)
  expect(label.title).toMatch(/not end-to-end latency/)
})

test('metric names are matched case-insensitively', () => {
  expect(describeMetric({ name: ' TTFB ', value: 10 }).text).toBe('TTFB 10ms')
})

test('unknown metrics fall back to a readable name', () => {
  const label = describeMetric({ name: 'first_audio-ms', value: 12 })
  expect(label.text).toBe('first audio ms 12ms')
  expect(label.title).toBe('first audio ms, as reported by the agent.')
})

test('non-finite values render as 0', () => {
  expect(describeMetric({ name: 'ttfb', value: Number.NaN }).text).toBe('TTFB 0ms')
})

test('formatMetricName replaces separators', () => {
  expect(formatMetricName('time_to-first')).toBe('time to first')
})
