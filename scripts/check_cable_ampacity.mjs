#!/usr/bin/env node
/**
 * Sanity-check: parse UTP/ВВГнг ampacity without loops; run from repo root:
 *   node --experimental-strip-types scripts/check_cable_ampacity.mjs
 */
import { cableAmpacitySelfCheck } from '../frontend/src/cableAmpacity.ts'

const errors = cableAmpacitySelfCheck()
if (errors.length) {
  console.error('cableAmpacity self-check FAILED:')
  for (const e of errors) console.error(' -', e)
  process.exit(1)
}
console.log('cableAmpacity self-check OK')
