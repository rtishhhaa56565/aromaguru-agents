// In-page helper for cmp.wildberries.ru (WB Продвижение).
// Paste the whole file into Claude_Browser javascript_tool once per page load.
// After that: `await window.wbHistory()` on a campaign page (/campaigns/edit/<id>)
// clicks the "Скачать историю изменений" button, intercepts the XLSX the page
// itself downloads (same auth the page uses — no tokens touched), and returns
// the parsed sheets as plain JSON rows.
//
// Why intercept instead of fetch(): the download goes to ads-gate.wildberries.ru
// with a header the SPA attaches itself; calling fetch() from outside gives 401
// ("named cookie not present"). Letting the page do its own request is the only
// route that needs no credentials.
(function () {
  if (!window.__wbh) {
    window.__wbh = { pending: [] };
    const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, u) { this.__u = String(u); return oo.apply(this, arguments); };
    XMLHttpRequest.prototype.send = function (b) {
      if (this.__u && this.__u.includes('/history/xlsx')) {
        this.addEventListener('loadend', () => {
          const st = this.status, r = this.response, url = this.__u;
          const done = (bytes) => { const w = window.__wbh.pending.shift(); const v = { status: st, bytes, url }; if (w) w(v); else window.__wbh.last = v; };
          if (r instanceof Blob) r.arrayBuffer().then(ab => done(new Uint8Array(ab)));
          else if (r instanceof ArrayBuffer) done(new Uint8Array(r));
          else done(null);
        });
      }
      return os.apply(this, arguments);
    };
  }

  async function inflate(u8, f, dv) {
    const nlen = dv.getUint16(f.lho + 26, true), elen = dv.getUint16(f.lho + 28, true);
    const start = f.lho + 30 + nlen + elen;
    let data = u8.slice(start, start + f.csize);
    if (f.method === 8) {
      const ds = new DecompressionStream('deflate-raw');
      const w = ds.writable.getWriter(); w.write(data); w.close();
      data = new Uint8Array(await new Response(ds.readable).arrayBuffer());
    }
    return new TextDecoder().decode(data);
  }

  // Minimal XLSX reader: zip central directory + sheet XML -> array of rows.
  async function xlsxToRows(u8) {
    const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
    let eocd = -1;
    for (let i = u8.length - 22; i >= 0; i--) { if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; } }
    const n = dv.getUint16(eocd + 10, true); let p = dv.getUint32(eocd + 16, true); const files = [];
    for (let k = 0; k < n; k++) {
      const f = { method: dv.getUint16(p + 10, true), csize: dv.getUint32(p + 20, true), lho: dv.getUint32(p + 42, true) };
      const nl = dv.getUint16(p + 28, true), el = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true);
      f.name = new TextDecoder().decode(u8.slice(p + 46, p + 46 + nl)); files.push(f); p += 46 + nl + el + cl;
    }
    let shared = [];
    const ss = files.find(f => f.name === 'xl/sharedStrings.xml');
    if (ss) { const x = new DOMParser().parseFromString(await inflate(u8, ss, dv), 'text/xml'); shared = [...x.getElementsByTagName('si')].map(si => si.textContent); }
    const out = {};
    for (const f of files.filter(f => /^xl\/worksheets\/sheet\d+\.xml$/.test(f.name))) {
      const x = new DOMParser().parseFromString(await inflate(u8, f, dv), 'text/xml'); const rows = [];
      for (const row of x.getElementsByTagName('row')) {
        const cells = [];
        for (const c of row.getElementsByTagName('c')) {
          const ref = c.getAttribute('r').replace(/\d+/, '');
          const col = [...ref].reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1;
          const t = c.getAttribute('t'); let v = '';
          if (t === 'inlineStr') v = c.textContent;
          else if (t === 's') v = shared[+(c.getElementsByTagName('v')[0]?.textContent)] ?? '';
          else v = c.getElementsByTagName('v')[0]?.textContent ?? '';
          cells[col] = v;
        }
        for (let i = 0; i < cells.length; i++) if (cells[i] === undefined) cells[i] = '';
        rows.push(cells);
      }
      out[f.name.replace('xl/worksheets/', '').replace('.xml', '')] = rows;
    }
    return out;
  }

  // The button has no accessible name; identify it by its clock-arrow icon path,
  // fall back to "icon-only button in the title row, right half of the screen".
  window.__findHistBtn = function () {
    const btns = [...document.querySelectorAll('button.ant-btn-icon-only')];
    let b = btns.find(b => (b.querySelector('path')?.getAttribute('d') || '').startsWith('M8 6H5.114'));
    if (!b) b = btns.find(b => { const r = b.getBoundingClientRect(); return r.y > 40 && r.y < 220 && r.x > window.innerWidth * 0.5; });
    return b || null;
  };

  // since / until: 'YYYY-MM-DD' (MSK, inclusive). Rows outside the range are dropped
  // so a campaign with an hourly bidder does not return 700 rows into the chat.
  window.wbHistory = async function (since, until) {
    const btn = window.__findHistBtn();
    if (!btn) return { error: 'history button not found (not a campaign page, or layout changed)' };
    const p = new Promise(res => window.__wbh.pending.push(res));
    btn.click();
    const res = await Promise.race([p, new Promise(r => setTimeout(() => r({ timeout: true }), 20000))]);
    if (res.timeout) return { error: 'timeout waiting for /history/xlsx' };
    if (res.status !== 200 || !res.bytes) return { error: 'http ' + res.status };
    const sheets = await xlsxToRows(res.bytes);
    // sheet1 = "Кампания" (key/value card), sheet2 = "История изменений" (table)
    const card = {}; for (const r of (sheets.sheet1 || [])) if (r[1]) card[r[1]] = r[2] ?? '';
    const tbl = sheets.sheet2 || []; const header = tbl[0] || [];
    let rows = tbl.slice(1).map(r => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ''])));
    const total = rows.length; const tsKey = header.find(h => /Дата и время/i.test(h)) || header[header.length - 1];
    if (since) rows = rows.filter(r => String(r[tsKey]).slice(0, 10) >= since);
    if (until) rows = rows.filter(r => String(r[tsKey]).slice(0, 10) <= until);
    return { url: res.url, card, header, rows, total_rows: total, since: since || null, until: until || null };
  };
  return 'ready';
})();
