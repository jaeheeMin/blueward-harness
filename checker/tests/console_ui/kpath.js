// 전체 실측(measure.js)과 부품 수집(parts.py)이 같은 경로 문자열을 쓰도록 한 곳에 둔다.
function __bhCls(e) {
  var v = (e.tagName.toLowerCase() === 'svg' || typeof e.className !== 'string') ? (e.getAttribute('class') || '') : e.className;
  return String(v).trim().replace(/\s+/g, ' ');
}
function __bhPath(e, depth) {
  var parts = [], n = e;
  for (var i = 0; i < depth && n && n.nodeType === 1; i++) {
    var s = n.tagName.toLowerCase();
    if (n.id) { parts.unshift(s + '#' + n.id); break; }
    var c = __bhCls(n).split(/\s+/).filter(Boolean).slice(0, 3);
    if (c.length) s += '.' + c.join('.');
    else { var idx = 1, p = n; while ((p = p.previousElementSibling)) if (p.tagName === n.tagName) idx++; s += ':nth-of-type(' + idx + ')'; }
    parts.unshift(s);
    n = n.parentElement;
  }
  return parts.join(' > ');
}
