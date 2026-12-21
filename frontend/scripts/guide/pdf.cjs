// node pdf.cjs <guide.html> <out.pdf> — обложка без полей + тело с полями и номерами страниц, склейка через pypdf
const { chromium } = require('playwright-core');
const { execFileSync } = require('child_process');
const fs = require('fs'); const os = require('os'); const path = require('path');
(async () => {
  const [src, out] = process.argv.slice(2);
  const exe = process.env.CHROME || '/usr/bin/google-chrome';
  const b = await chromium.launch({ executablePath: exe, args: ['--no-sandbox'] });
  const p = await b.newPage();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'guide-'));
  const url = 'file://' + path.resolve(src);
  await p.goto(url + '?part=cover', { waitUntil: 'networkidle' });
  await p.pdf({ path: tmp + '/cover.pdf', format: 'A4', printBackground: true, margin: { top: 0, bottom: 0, left: 0, right: 0 }, pageRanges: '1' });
  await p.goto(url + '?part=body', { waitUntil: 'networkidle' });
  await p.pdf({ path: tmp + '/body.pdf', format: 'A4', printBackground: true, displayHeaderFooter: true,
    headerTemplate: '<span></span>',
    footerTemplate: '<div style="width:100%;font:8px sans-serif;color:#8a948f;padding:0 15mm;display:flex;justify-content:space-between"><span>Alexandria · руководство пользователя</span><span class="pageNumber"></span></div>',
    margin: { top: '12mm', bottom: '14mm', left: '15mm', right: '15mm' } });
  await b.close();
  execFileSync(process.env.PY || 'python3', ['-c', `
import sys; from pypdf import PdfWriter
w=PdfWriter(); [w.append(f) for f in sys.argv[1:3]]; w.write(sys.argv[3])`, tmp + '/cover.pdf', tmp + '/body.pdf', out]);
  console.log('pdf:', out, Math.round(fs.statSync(out).size / 1024) + ' KB');
})().catch(e => { console.error(e); process.exit(1); });
