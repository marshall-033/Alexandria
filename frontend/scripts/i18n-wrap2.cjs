#!/usr/bin/env node
/*
 * Второй проход кодмода (после i18n-wrap.cjs): оборачивает в t() оставшиеся русские строки,
 * кроме данных — сравнений, ключей, полей-данных (name/unit/sku/…), аргументов api.*,
 * марок кабеля и шифров (строк без строчных русских букв).
 * Запуск: node scripts/i18n-wrap2.cjs [--dry] файлы…
 */
const fs = require('fs'); const path = require('path'); const ts = require('typescript')
const CYR = /[а-яё]/
const DATA_KEYS = new Set(['name', 'unit', 'sku', 'type', 'kind', 'code', 'mark', 'cable', 'des', 'group', 'category', 'value',
  'key', 'id', 'brand', 'product_type', 'section', 'status', 'role', 'line', 'room', 'floor', 'folder', 'path', 'url', 'icon'])
const MARKS = /ВВГ|NYM|UTP|FTP|ПВС|ШВВП|КВВГ|ПуГВ|АВВГ|ВБбШв|ОКЛ|ОКС|\d×\d/
const dry = process.argv.includes('--dry')
for (const file of process.argv.slice(2).filter(a => a !== '--dry')) {
  const code = fs.readFileSync(file, 'utf8')
  const src = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const edits = []
  const skip = node => {
    let n = node
    while (n.parent) {
      const p = n.parent
      if (ts.isCallExpression(p)) {
        const c = p.expression.getText(src)
        if (p.expression === n) return true
        if (/^(t|tk|tr)$/.test(c)) return true
        if (/^api\.|JSON\.stringify|fetch|request|localStorage|console\.|new RegExp|\.(includes|startsWith|endsWith|indexOf|has|get|set|split|replace|match|test|find|filter)$/.test(c)) return true
      }
      if (ts.isBinaryExpression(p) && /^(===|!==|==|!=)$/.test(p.operatorToken.getText(src))) return true
      if (ts.isCaseClause(p) || ts.isElementAccessExpression(p) || ts.isImportDeclaration(p) || ts.isExportDeclaration(p)) return true
      if (ts.isPropertyAssignment(p)) {
        if (p.name === n) return true
        if (DATA_KEYS.has(p.name.getText(src).replace(/['"]/g, ''))) return true
      }
      if (ts.isJsxAttribute(p) && ['key', 'value', 'id', 'name', 'type', 'to', 'href', 'className'].includes(p.name.getText(src))) return true
      if (ts.isTypeNode(p) || ts.isLiteralTypeNode(p)) return true
      if (ts.isVariableDeclaration(p) || ts.isFunctionLike(p) || ts.isBlock(p) || ts.isSourceFile(p) || ts.isReturnStatement(p)) return false
      n = p
    }
    return false
  }
  ;(function v(n) {
    const lit = ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)
    if ((lit || ts.isTemplateExpression(n)) && CYR.test(n.getText(src)) && !MARKS.test(n.getText(src)) && !skip(n)) {
      if (n.parent && ts.isJsxAttribute(n.parent)) edits.push([n.getStart(src), n.end, `{t(${JSON.stringify(n.text).replace(/^"|"$/g, "'").replace(/\\"/g, '"')})}`])
      else if (lit) edits.push([n.getStart(src), n.end, `t('${n.text.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n')}')`])
      else {
        let text = n.head.text; const vars = []
        n.templateSpans.forEach((sp, i) => { text += `{v${i}}` + sp.literal.text; vars.push(`v${i}: ${sp.expression.getText(src)}`) })
        edits.push([n.getStart(src), n.end, `t('${text.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n')}', { ${vars.join(', ')} })`])
      }
      return
    }
    ts.forEachChild(n, v)
  })(src)
  if (!edits.length) continue
  if (dry) { for (const e of edits) console.log(file + ':' + (src.getLineAndCharacterOfPosition(e[0]).line + 1) + '  ' + code.slice(e[0], e[1]).slice(0, 80).replace(/\n/g, ' ')); continue }
  edits.sort((a, b) => b[0] - a[0]); let out = code
  for (const [s, e, r] of edits) out = out.slice(0, s) + r + out.slice(e)
  if (!/import\s*\{[^}]*\bt\b[^}]*\}\s*from\s*['"][./]*i18n['"]/.test(out)) {
    let rel = path.relative(path.dirname(file), path.join(__dirname, '..', 'src', 'i18n')).replace(/\\/g, '/')
    if (!rel.startsWith('.')) rel = './' + rel
    out = `import { t } from '${rel}'\n` + out
  }
  fs.writeFileSync(file, out); console.log(edits.length, file)
}
