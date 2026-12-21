// Переименовывает локальные переменные/параметры `t` (тень функции перевода t из i18n) в `tt`.
// Вызовы t('…') внутри их области остаются вызовами перевода.
const fs = require('fs'); const ts = require('typescript')
for (const file of process.argv.slice(2)) {
  const code = fs.readFileSync(file, 'utf8')
  const src = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const edits = []
  const isT = n => ts.isIdentifier(n) && n.text === 't'
  function scopeOf(decl) {
    let n = decl.parent
    while (n && !(ts.isFunctionLike(n) || ts.isBlock(n) || ts.isSourceFile(n))) n = n.parent
    return n
  }
  function renameIn(scope) {
    (function walk(n) {
      if (isT(n)) {
        const p = n.parent
        const callee = p && ts.isCallExpression(p) && p.expression === n
        const propName = p && ((ts.isPropertyAccessExpression(p) && p.name === n) || (ts.isPropertyAssignment(p) && p.name === n)
          || (ts.isPropertySignature(p) && p.name === n))
        const shorthand = p && ts.isShorthandPropertyAssignment(p)
        const bindingProp = p && ts.isBindingElement(p) && p.propertyName === n
        if (!callee && !propName && !bindingProp) edits.push([n.getStart(src), n.end, shorthand ? 't: tt' : 'tt'])
      }
      ts.forEachChild(n, walk)
    })(scope)
  }
  ;(function visit(n) {
    if ((ts.isParameter(n) || ts.isVariableDeclaration(n)) && isT(n.name)) { const s = scopeOf(n); if (s && !ts.isSourceFile(s)) renameIn(s) }
    if (ts.isBindingElement(n) && isT(n.name) && !n.propertyName) {
      // { t, ... } в параметрах → { t: tt, ... }
      edits.push([n.name.getStart(src), n.name.end, ts.isArrayBindingPattern(n.parent) ? 'tt' : 't: tt']); let s = n.parent; while (s && !ts.isFunctionLike(s)) s = s.parent
      if (s) { const body = s.body; if (body) renameIn(body) }
    }
    ts.forEachChild(n, visit)
  })(src)
  const seen = new Set(); const uniq = edits.filter(e => { const k = e[0]; if (seen.has(k)) return false; seen.add(k); return true })
  uniq.sort((a, b) => b[0] - a[0]); let out = code
  for (const [s, e, r] of uniq) out = out.slice(0, s) + r + out.slice(e)
  if (uniq.length) { fs.writeFileSync(file, out); console.log(uniq.length, file) }
}
