#!/usr/bin/env node
/*
 * Собирает все строки перевода: t('…') во фронтенде + тексты ошибок сервера (detail="…").
 * Пишет src/locales/_keys.json (отсортированный список) и сообщает, сколько строк
 * не переведено в каждом src/locales/<код>.json. Запуск: node scripts/i18n-extract.cjs
 */
const fs = require('fs')
const path = require('path')
const ts = require('typescript')

const ROOT = path.join(__dirname, '..')
const SRC = path.join(ROOT, 'src')
const BACKEND = path.join(ROOT, '..', 'backend', 'app')
const keys = new Set()

function walk(dir, exts, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name)
    if (e.isDirectory()) { if (!['node_modules', 'locales', '__pycache__'].includes(e.name)) walk(p, exts, out) }
    else if (exts.some(x => p.endsWith(x))) out.push(p)
  }
  return out
}

for (const f of walk(SRC, ['.ts', '.tsx'])) {
  const code = fs.readFileSync(f, 'utf8')
  if (!code.includes('t(')) continue
  const sf = ts.createSourceFile(f, code, ts.ScriptTarget.Latest, true, f.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  ;(function v(n) {
    if (ts.isCallExpression(n) && ts.isIdentifier(n.expression) && n.expression.text === 't' && n.arguments.length) {
      const a = n.arguments[0]
      if (ts.isStringLiteral(a) || ts.isNoSubstitutionTemplateLiteral(a)) keys.add(a.text)
    }
    ts.forEachChild(n, v)
  })(sf)
}

// Сообщения сервера, которые показываются пользователю как есть (api.ts переводит их через t()).
if (fs.existsSync(BACKEND)) {
  const re = /detail\s*=\s*(?:f?)("([^"\\{}]|\\.)*[А-Яа-яЁё]([^"\\{}]|\\.)*")/g
  for (const f of walk(BACKEND, ['.py'])) {
    const code = fs.readFileSync(f, 'utf8')
    for (const m of code.matchAll(re)) {
      if (m[0].includes('f"')) continue
      try { keys.add(JSON.parse(m[1])) } catch { /* пропуск */ }
    }
  }
}

const list = [...keys].filter(k => /[А-Яа-яЁё]/.test(k)).sort()
fs.writeFileSync(path.join(SRC, 'locales', '_keys.json'), JSON.stringify(list, null, 1) + '\n')
console.log(`строк: ${list.length}`)
for (const f of fs.readdirSync(path.join(SRC, 'locales')).filter(x => /^[a-z]{2}\.json$/.test(x))) {
  const d = JSON.parse(fs.readFileSync(path.join(SRC, 'locales', f), 'utf8'))
  const missing = list.filter(k => !d[k]).length
  console.log(`${f}: не переведено ${missing}`)
}
