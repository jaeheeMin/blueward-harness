/* 결과 보고용 작은 마크다운 렌더러. 모든 글자는 textContent 로만 넣고, 링크는 http(s) 만 허용한다. */
(function () {
  'use strict';

  function el(tag, cls) { var e = document.createElement(tag); if (cls) e.className = cls; return e; }
  function text(s) { return document.createTextNode(s); }

  function safeUrl(u) {
    try {
      var p = new URL(u);
      return (p.protocol === 'http:' || p.protocol === 'https:') ? p.href : null;
    } catch (e) { return null; }
  }

  // 인라인: `코드`, **굵게**, [글](주소)
  var INLINE_SRC = /`([^`\n]+)`|\*\*([^*\n]+?)\*\*|\[([^\]\n]+)\]\(([^)\s]+)\)/g;
  function inline(parent, src) {
    var last = 0, m, INLINE = new RegExp(INLINE_SRC.source, 'g');
    while ((m = INLINE.exec(src))) {
      if (m.index > last) parent.appendChild(text(src.slice(last, m.index)));
      if (m[1] !== undefined) {
        var c = el('code'); c.textContent = m[1]; parent.appendChild(c);
      } else if (m[2] !== undefined) {
        var b = el('strong'); inline(b, m[2]); parent.appendChild(b);
      } else {
        var href = safeUrl(m[4]);
        if (href) {
          var a = el('a'); a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer';
          a.textContent = m[3]; parent.appendChild(a);
        } else {
          parent.appendChild(text(m[3] + ' (' + m[4] + ')'));
        }
      }
      last = INLINE.lastIndex;
    }
    if (last < src.length) parent.appendChild(text(src.slice(last)));
  }

  // GFM 표: 머리줄 + 구분줄(---, 정렬 콜론은 무시) + 본문줄. 셀은 `코드` 안의 | 와 \| 를 나누지 않는다.
  var TABLE_SEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
  function splitRow(line) {
    var s = line.trim(), cells = [], cur = '', tick = false;
    if (s.charAt(0) === '|') s = s.slice(1);
    for (var k = 0; k < s.length; k++) {
      var ch = s.charAt(k);
      if (ch === '\\' && s.charAt(k + 1) === '|') { cur += '|'; k++; continue; }
      if (ch === '`') tick = !tick;
      if (ch === '|' && !tick) { cells.push(cur.trim()); cur = ''; continue; }
      cur += ch;
    }
    if (cur.trim() !== '' || s.charAt(s.length - 1) !== '|') cells.push(cur.trim());
    return cells;
  }
  function isTableStart(lines, i) {
    return i + 1 < lines.length && lines[i].indexOf('|') >= 0 && lines[i + 1].indexOf('-') >= 0
      && TABLE_SEP.test(lines[i + 1]) && (lines[i + 1].indexOf('|') >= 0 || lines[i].indexOf('|') >= 0)
      && splitRow(lines[i]).length === splitRow(lines[i + 1]).length;
  }
  function buildTable(head, rows) {
    var wrap = el('div', 'md-table'), t = el('table'), th = el('thead'), tr = el('tr');
    head.forEach(function (c) { var x = el('th'); inline(x, c); tr.appendChild(x); });
    th.appendChild(tr); t.appendChild(th);
    var tb = el('tbody');
    rows.forEach(function (r) {
      var row = el('tr');
      for (var k = 0; k < head.length; k++) { var td = el('td'); inline(td, r[k] || ''); row.appendChild(td); }
      tb.appendChild(row);
    });
    t.appendChild(tb); wrap.appendChild(t);
    return wrap;
  }

  function render(src) {
    var root = el('div', 'md');
    var lines = String(src == null ? '' : src).replace(/\r\n?/g, '\n').split('\n');
    var i = 0, para = [], lastLevel = 2;  // 제목은 h3 부터 시작하고(바깥 카드·화면 제목이 h1·h2), 한 번에 한 단계씩만 깊어진다(R-TYPE-2)
    function flush() {
      if (!para.length) return;
      var p = el('p');
      para.forEach(function (ln, k) { if (k) p.appendChild(el('br')); inline(p, ln); });
      root.appendChild(p); para = [];
    }
    while (i < lines.length) {
      var line = lines[i], m;
      if ((m = /^\s*```/.exec(line))) {
        flush();
        var buf = []; i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++; }
        i++;
        var pre = el('pre'), code = el('code');
        code.textContent = buf.join('\n'); pre.appendChild(code);
        pre.tabIndex = 0; root.appendChild(pre);
        continue;
      }
      if ((m = /^(#{1,6})\s+(.*)$/.exec(line))) {
        flush();
        var lv = Math.min(6, m[1].length + 2, lastLevel + 1); lastLevel = lv;
        var hd = el('h' + lv, 'md-h');
        inline(hd, m[2].trim()); root.appendChild(hd); i++;
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        flush();
        var ordered = /^\s*\d+[.)]\s+/.test(line);
        var list = el(ordered ? 'ol' : 'ul');
        while (i < lines.length && (m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(lines[i]))) {
          var li = el('li');
          var depth = Math.min(3, Math.floor(m[1].replace(/\t/g, '  ').length / 2));
          if (depth) li.style.marginLeft = (depth * 1.25) + 'em';
          inline(li, m[3]); list.appendChild(li); i++;
        }
        root.appendChild(list);
        continue;
      }
      if ((m = /^>\s?(.*)$/.exec(line))) {
        flush();
        var q = el('blockquote'), qb = [];
        while (i < lines.length && (m = /^>\s?(.*)$/.exec(lines[i]))) { qb.push(m[1]); i++; }
        inline(q, qb.join(' ')); root.appendChild(q);
        continue;
      }
      if (isTableStart(lines, i)) {
        flush();
        var thead = splitRow(line), trows = []; i += 2;
        while (i < lines.length && lines[i].indexOf('|') >= 0 && !/^\s*$/.test(lines[i])) { trows.push(splitRow(lines[i])); i++; }
        root.appendChild(buildTable(thead, trows));
        continue;
      }
      if (/^\s*$/.test(line)) { flush(); i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flush(); root.appendChild(el('hr')); i++; continue; }
      para.push(line.trim()); i++;
    }
    flush();
    return root;
  }

  window.BHMarkdown = { render: render };
})();
