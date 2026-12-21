#!/usr/bin/env node
/*
 * Кодмод: оборачивает видимый пользователю русский текст в t('…') (см. src/i18n.ts).
 * Работает по AST TypeScript, правит только:
 *   - текст в разметке JSX:            <b>Текст</b>            → <b>{t('Текст')}</b>
 *   - подписи-атрибуты JSX:            placeholder="Текст"     → placeholder={t('Текст')}
 *   - строки внутри {…} в JSX (тернарники, ||, &&) и шаблоны `${n} поз.` → t('{v0} поз.', { v0: n })
 *   - аргументы alert/confirm/prompt и сеттеров сообщений (setError, setMsg, …)
 *   - поля label/title/hint/placeholder/name/short/text/message в объектных литералах
 * Значения, которые сравниваются (===, case) или уходят в API, не трогает.
 * Запуск: node scripts/i18n-wrap.cjs src/pages/Foo.tsx [...]
 */
const fs = require('fs')
const path = require('path')
const ts = require('typescript')

const CYR = /[А-Яа-яЁё]/
const ATTRS = new Set(['placeholder', 'title', 'label', 'aria-label', 'alt', 'hint', 'tooltip', 'emptyText', 'confirmText'])
const CALLS = new Set(['alert', 'confirm', 'prompt'])
const SETTER = /^set[A-Z]\w*(Err|Error|Msg|Message|Hint|Status|Note|Notice|Toast|Warn|Info|Text)$/
const OBJ_KEYS = new Set(['label', 'title', 'hint', 'placeholder', 'short', 'text', 'message', 'desc', 'description', 'caption', 'tip'])

function q(s) {
  return "'" + s.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n') + "'"
}

function isCompared(node) {
  const p = node.parent
  if (!p) return false
  if (ts.isBinaryExpression(p) && [ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken,
    ts.SyntaxKind.EqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsToken].includes(p.operatorToken.kind)) return true
  if (ts.isCaseClause(p)) return true
  if (ts.isCallExpression(p) && ts.isPropertyAccessExpression(p.expression)
      && ['includes', 'startsWith', 'endsWith', 'indexOf', 'has', 'get', 'set', 'replace', 'split', 'test', 'match'].includes(p.expression.name.text)) return true
  if (ts.isElementAccessExpression(p)) return true
  if (ts.isPropertyAssignment(p) && p.name === node) return true
  return false
}

function alreadyT(node) {
  const p = node.parent
  return p && ts.isCallExpression(p) && ts.isIdentifier(p.expression) && ['t', 'tk', 'tr'].includes(p.expression.text)
}

function insideJsxExpr(node) {
  // строка — «значение» внутри {…} в JSX: поднимаемся через ?:, ||, &&, ??, скобки
  let n = node
  while (n.parent) {
    const p = n.parent
    if (ts.isJsxExpression(p)) return !(p.parent && ts.isJsxAttribute(p.parent) && !ATTRS.has(p.parent.name.getText()))
    if (ts.isConditionalExpression(p) && (p.whenTrue === n || p.whenFalse === n)) { n = p; continue }
    if (ts.isParenthesizedExpression(p)) { n = p; continue }
    if (ts.isBinaryExpression(p) && [ts.SyntaxKind.BarBarToken, ts.SyntaxKind.AmpersandAmpersandToken,
      ts.SyntaxKind.QuestionQuestionToken].includes(p.operatorToken.kind) && p.right === n) { n = p; continue }
    if (ts.isBinaryExpression(p) && p.operatorToken.kind === ts.SyntaxKind.PlusToken) { n = p; continue }
    return false
  }
  return false
}

function inMessageCall(node) {
  let n = node
  while (n.parent) {
    const p = n.parent
    if (ts.isCallExpression(p) && p.arguments.includes(n)) {
      const e = p.expression
      const name = ts.isIdentifier(e) ? e.text : ts.isPropertyAccessExpression(e) ? e.name.text : ''
      return CALLS.has(name) || SETTER.test(name)
    }
    if (ts.isConditionalExpression(p) || ts.isParenthesizedExpression(p)
        || (ts.isBinaryExpression(p) && [ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken, ts.SyntaxKind.PlusToken].includes(p.operatorToken.kind))) { n = p; continue }
    return false
  }
  return false
}

function objLabel(node) {
  const p = node.parent
  return p && ts.isPropertyAssignment(p) && p.initializer === node && OBJ_KEYS.has(p.name.getText().replace(/['"]/g, ''))
}

function templateToT(node, src) {
  // `${a} поз. из ${b}` → t('{v0} поз. из {v1}', { v0: a, v1: b })
  let text = node.head.text
  const vars = []
  node.templateSpans.forEach((sp, i) => {
    text += `{v${i}}` + sp.literal.text
    vars.push(`v${i}: ${sp.expression.getText(src)}`)
  })
  return `t(${q(text)}, { ${vars.join(', ')} })`
}

function processFile(file) {
  const code = fs.readFileSync(file, 'utf8')
  const src = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true, file.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const edits = []

  function visit(node) {
    if (ts.isJsxText(node) && CYR.test(node.text)) {
      const raw = node.getFullText(src)
      const m = raw.match(/^(\s*)([\s\S]*?)(\s*)$/)
      const body = m[2].replace(/\s+/g, ' ')
      if (body) edits.push([node.pos + m[1].length, node.end - m[3].length, `{t(${q(body)})}`])
    } else if (ts.isJsxAttribute(node) && node.initializer && ts.isStringLiteral(node.initializer)
        && ATTRS.has(node.name.getText()) && CYR.test(node.initializer.text)) {
      edits.push([node.initializer.getStart(src), node.initializer.end, `{t(${q(node.initializer.text)})}`])
    } else if ((ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) && CYR.test(node.text)
        && !alreadyT(node) && !isCompared(node) && !(node.parent && ts.isJsxAttribute(node.parent))
        && !(node.parent && ts.isImportDeclaration(node.parent))
        && (insideJsxExpr(node) || inMessageCall(node) || objLabel(node))) {
      edits.push([node.getStart(src), node.end, `t(${q(node.text)})`])
      return
    } else if (ts.isTemplateExpression(node) && CYR.test(node.getText(src)) && !alreadyT(node)
        && (insideJsxExpr(node) || inMessageCall(node) || objLabel(node))) {
      edits.push([node.getStart(src), node.end, templateToT(node, src)])
      return
    }
    ts.forEachChild(node, visit)
  }
  visit(src)
  if (!edits.length) return 0

  edits.sort((a, b) => b[0] - a[0])
  let out = code
  for (const [s, e, r] of edits) out = out.slice(0, s) + r + out.slice(e)

  const hasImport = /import\s*\{[^}]*\bt\b[^}]*\}\s*from\s*['"][./]*i18n['"]/.test(out)
  if (!hasImport) {
    let rel = path.relative(path.dirname(file), path.join(__dirname, '..', 'src', 'i18n')).replace(/\\/g, '/')
    if (!rel.startsWith('.')) rel = './' + rel
    const lines = out.split('\n')
    let last = -1
    for (let i = 0; i < lines.length; i++) if (/^import .* from /.test(lines[i]) || /^} from /.test(lines[i])) last = i
    lines.splice(last + 1, 0, `import { t } from '${rel}'`)
    out = lines.join('\n')
  }
  fs.writeFileSync(file, out)
  return edits.length
}

let total = 0
for (const f of process.argv.slice(2)) {
  const n = processFile(f)
  total += n
  if (n) console.log(`${n}\t${f}`)
}
console.log(`всего: ${total}`)
