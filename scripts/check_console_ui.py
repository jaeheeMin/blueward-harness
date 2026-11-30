#!/usr/bin/env python3
"""웹 콘솔 UI 규칙 정적 검사 (UI_RULES.md 의 '정적' 규칙).

CSS·JS 소스를 읽어 규칙을 어긴 곳을 `파일:줄 R-번호 설명` 으로 낸다. 파이썬 3.9, 표준 라이브러리만 쓴다.
  종료 코드: 0 위반 없음 / 1 위반 있음 / 2 검사 못 함(파일을 못 읽음, 또는 검사 못 한 규칙이 있고 위반은 없음)
  '검사 못 함' 은 통과도 위반도 아니다(CLAUDE.md 7번). 따로 낸다.
예외: 같은 줄이나 바로 윗줄에 `/* ui-allow R-번호: 이유 */`, `// ui-allow R-번호: 이유`, `# ui-allow R-번호: 이유`.
이유가 비면 그 자체가 R-META-1 위반이다. 예외 목록은 매번 출력한다.
말투 판정은 휴리스틱(정규식)이다. 애매하면 '판단불가' 로 두고 위반으로 세지 않는다.
"""
import argparse
import ast
import bisect
import collections
import fnmatch
import json
import os
import re
import sys
HANGUL = re.compile(r'[가-힣]')


def jong(ch):
    o = ord(ch) - 0xAC00
    if o < 0 or o > 11171:
        return None
    return o % 28


PUNCT_TAIL = ' \t\n\r.,!?…~·:;)]}"\'`>-–—*•▸▶→←↑↓✓✕×%'

RE_PAST = re.compile(r'(했|됐|였|았|었|겠|랐|쳤|렸|뒀|췄|갔|왔|봤|썼|줬|켰|폈|섰|났|탔|졌|웠|랬|혔|뤘)(어|지|네|다|는데|거든|잖아|군|구나|니|나)$')
RE_STATE = re.compile(r'(있|없|같|않|못|아니|좋|싫|많|적|괜찮|다르|모르|맞|느리|빠르)(어|아|지|네|다|구나|군|야|래|라)$')
RE_SPEC = re.compile(r'^(몰라|알아|아냐|아니야|그래|맞아|글쎄)$')
RE_GEYA = re.compile(r'(거야|이야|거든|거지|잖아|는데)$')
RE_JA = re.compile(r'(하자|해라|하라|보자|가자|쓰자)$')
NOUN_EXC = set('분야 시야 언어 영어 단어 용어 한국어 검색어 목적지 사용자 작성자 담당자 요청자 승인자 개발자 관리자 검토자 대상자 소유자 참여자 수신자 발신자 아이디 리뷰어 메뉴 이야기 이유'.split())
NOUN_ENDS = set('문서 지도 정도 온도 강도 속도 경로 도로 보고 공고 경고 신고 광고 예고 화면 지면 측면 단면 표면 이면 장면 회의 동의 합의 협의 논의 주의 임의 결과 성과 효과 학과 전체 이전 이후 이내 이상 이하 안내 내용 시도 허가 불가 가능 필요 확인 취소 연결 없음 완료 대기 진행 실패 성공 오류 상태 선택 목록 구조 요구사항 이미지 스타일 스킬 커서 도구 파일 버전 설정 여부 이름 종류 방법 순서 위치 개수 시간 이유'.split())
RE_FRAG = re.compile(r'(은|는|이|가|을|를|의|에|에서|로|으로|과|와|도|만|까지|부터|보다|처럼|라고|고|며|면|서|지만|으며|으면|한|된|인|할|될|하는|되는|하고|하며|하면|해서|해도|인데|던|은데|려면|려고|도록|등|및|또는|때|중|전|후|뒤|앞|동안|대로|따라|위해|위한|통해|대한|관한)$')
SENT_SPLIT = re.compile(r'(?<=[.?!…])\s+|\n+')


def tail_class(core, t, words):
    if core.endswith('중') or core in NOUN_ENDS:
        return ('라벨', 'noun-whitelist')
    if core.endswith('다') and len(core) >= 2:
        prev = core[-2]
        if prev in '했됐았었였겠있없니이' or jong(prev) == 4 or prev == '는':
            return ('반말', '평어 -다')
        if core in ('아니다', '이다'):
            return ('반말', '평어 -다')
    if re.search(r'(어|아|여|워|춰|쳐|켜|커|려|써|둬|라|나|네|게|래|지|까)$', core) and len(core) >= 2 and core not in NOUN_EXC and not re.search(r'(기|자)$', core):
        if len(words) >= 2 or len(core) >= 3:
            if re.search(r'(어|아|여|워|춰|쳐|켜|커|려|써|둬)$', core):
                return ('반말', '-어/-아 계열(추정)')
            return ('판단불가', 'possible-verb-ending')
    if RE_FRAG.search(core) and len(core) <= 12 and len(words) >= 2:
        return ('판단불가', 'fragment-particle')
    if re.search(r'(은|는|을|를|에|의|와|과|도|고|며|면|서|로)$', core) and len(core) >= 2:
        return ('판단불가', 'fragment-particle')
    if len(t) <= 24 and len(words) <= 5:
        return ('라벨', 'short')
    if re.search(r'(기|음|함|됨|임|중|전|후|등|수|것|곳|때|값|량|율|명|형|식|표|칸|란|창|판|탭|줄|쪽|내|외|상|하)$', core):
        return ('라벨', 'noun-ending')
    return ('판단불가', 'long-unknown-ending')


def classify_clause(s):
    t = s.strip()
    # '…했어요: {}' 처럼 끝에 값/주소가 붙으면 값 앞 문장으로 판정한다(확실한 어미일 때만, 아니면 조각)
    mv = re.match(r'^(.*?[가-힣][^{}]*?)[\s:：,·\-]*(\{\}|https?://\S+|[A-Za-z]:\\\S+)\s*$', t)
    if mv and HANGUL.search(mv.group(1)):
        head = classify_clause(mv.group(1))
        if head[0] in ('해요체', '합쇼체', '반말'):
            return head
    tv = t.endswith('{}')
    t = t.rstrip(PUNCT_TAIL) if not tv else t
    if not HANGUL.search(t):
        return ('', 'no-hangul')
    words = re.split(r'\s+', t)
    last = re.sub(r'[^가-힣A-Za-z0-9{}]+$', '', words[-1])
    if last.endswith('{}') or not last:
        return ('판단불가', 'fragment-value')
    m = re.search(r'[가-힣]+$', last)
    if not m:
        return ('라벨', 'short-latin-end') if len(t) <= 24 and len(words) <= 5 else ('판단불가', 'ends-non-hangul')
    core = m.group(0)
    if core in ('줘', '봐') and len(words) >= 2:
        return ('반말', '-줘/-봐')
    if core.endswith('요') and core not in ('필요', '중요', '개요', '수요', '불필요', '요'):
        return ('해요체', '-요')
    if core.endswith('세요'):
        return ('해요체', '-세요')
    if re.search(r'(습니다|입니다|합니다|됩니다|니다|니까|십시오)$', core):
        return ('합쇼체', '-ㅂ니다')
    if RE_PAST.search(core) and len(core) >= 2:
        return ('반말', '과거/상태 -어·지·네·다')
    if core in ('달라', '달라서', '다르다') or core.endswith('달라'):
        return ('반말', '있/없/같/않 계열')
    if RE_STATE.search(core) and len(core) >= 2 and core not in NOUN_EXC:
        return ('반말', '있/없/같/않 계열')
    if RE_SPEC.match(core):
        return ('반말', '단답 반말')
    if len(core) >= 2 and core[-1] in '게래까' and jong(core[-2]) == 8 and core not in ('길게', '멀게', '달게', '갈래'):
        return ('반말', '-ㄹ게/-ㄹ래/-ㄹ까')
    if core.endswith('줘') and len(core) >= 2:
        return ('반말', '-줘')
    if re.search(r'(해|봐|돼)$', core) and len(core) >= 2 and core not in NOUN_EXC:
        return ('반말', '-해/-봐/-돼')
    if core.endswith('야') and len(core) >= 2 and core not in NOUN_EXC:
        return ('반말', '-야')
    if RE_JA.search(core) and len(core) >= 2:
        return ('반말', '-하자/-해라')
    if RE_GEYA.search(core) and len(core) >= 3:
        return ('반말', '-거야/-잖아/-는데')
    return tail_class(core, t, words)


def classify(text):
    if not HANGUL.search(text):
        return ('', 'no-hangul')
    res = []
    paren = re.findall(r'[(（]([^()（）]*)[)）]', text)
    main = re.sub(r'\s*[(（][^()（）]*[)）]', '', text)
    for p in [q for q in SENT_SPLIT.split(main)] + paren:
        if not p or not p.strip():
            continue
        for q in re.split(r'\s[·|/—–]\s', p):
            r = classify_clause(q)
            if r[0]:
                res.append(r)
    if not res:
        return ('', 'no-hangul')
    tones = [r[0] for r in res]
    if '반말' in tones:
        r = next(r for r in res if r[0] == '반말')
        return ('반말', r[1] + (' (혼용)' if '해요체' in tones else ''))
    for want in ('해요체', '합쇼체'):
        if want in tones:
            return (want, next(r for r in res if r[0] == want)[1])
    return res[-1]

# ---------------------------------------------------------------- JS 토큰
def js_tokens(src):
    out = []
    n = len(src)
    state = {'prev': ''}

    def scan_code(i, stop_on_close_brace=False):
        depth = 0
        while i < n:
            c = src[i]
            if c == '/' and i + 1 < n and src[i + 1] == '/':
                j = src.find('\n', i)
                i = n if j < 0 else j
                continue
            if c == '/' and i + 1 < n and src[i + 1] == '*':
                j = src.find('*/', i + 2)
                i = n if j < 0 else j + 2
                continue
            if c in '\'"':
                j = i + 1
                buf = []
                while j < n and src[j] != c:
                    if src[j] == '\\' and j + 1 < n:
                        e = src[j + 1]
                        if e == 'n':
                            buf.append('\n')
                        elif e == 'u' and re.match(r'[0-9a-fA-F]{4}', src[j + 2:j + 6]):
                            buf.append(chr(int(src[j + 2:j + 6], 16)))
                            j += 4
                        elif e == '\n':
                            pass
                        else:
                            buf.append(e)
                        j += 2
                        continue
                    if src[j] == '\n':
                        break
                    buf.append(src[j])
                    j += 1
                out.append((i, j + 1, ''.join(buf), 'str'))
                i = j + 1
                state['prev'] = 'S'
                continue
            if c == '`':
                i = scan_tpl(i)
                state['prev'] = 'S'
                continue
            if c == '/':
                if state['prev'] in ('', '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^'):
                    j = i + 1
                    incls = False
                    while j < n:
                        ch = src[j]
                        if ch == '\\':
                            j += 2
                            continue
                        if ch == '[':
                            incls = True
                        elif ch == ']':
                            incls = False
                        elif ch == '/' and not incls:
                            break
                        elif ch == '\n':
                            break
                        j += 1
                    if j < n and src[j] == '/':
                        out.append((i, j + 1, src[i:j + 1], 'regex'))
                        j += 1
                        while j < n and src[j].isalpha():
                            j += 1
                        i = j
                        state['prev'] = 'R'
                        continue
                state['prev'] = '/'
                i += 1
                continue
            if stop_on_close_brace:
                if c == '{':
                    depth += 1
                elif c == '}':
                    if depth == 0:
                        return i
                    depth -= 1
            if not c.isspace():
                state['prev'] = 'a' if (c.isalnum() or c in '_$') else c
            i += 1
        return i

    def scan_tpl(i):
        start = i
        j = i + 1
        buf = []
        while j < n and src[j] != '`':
            if src[j] == '\\' and j + 1 < n:
                buf.append(src[j + 1])
                j += 2
                continue
            if src[j] == '$' and j + 1 < n and src[j + 1] == '{':
                buf.append('{}')
                j = scan_code(j + 2, True) + 1
                continue
            buf.append(src[j])
            j += 1
        out.append((start, j + 1, ''.join(buf), 'tpl'))
        return j + 1

    scan_code(0)
    out.sort()
    return out


def match_open(before):
    """before 끝에서 거슬러 올라가 가장 가까운 안 닫힌 '(' 의 위치. 없으면 -1."""
    d = 0
    q = len(before) - 1
    while q >= 0:
        ch = before[q]
        if ch in ')]}':
            d += 1
        elif ch in '([{':
            if d == 0:
                return q
            d -= 1
        q -= 1
    return -1


def back_context(src, start):
    pre = src[max(0, start - 400):start]
    depth = 0
    k = len(pre) - 1
    while k >= 0:
        ch = pre[k]
        if ch in ')]}':
            depth += 1
        elif ch in '([{':
            if depth == 0:
                break
            depth -= 1
        elif ch in ',;' and depth == 0:
            break
        k -= 1
    seg = pre[k + 1:]
    opener = pre[k] if k >= 0 else ''
    before = pre[:k + 1]
    m = re.match(r"""\s*(['"]?)([A-Za-z_][\w-]*)\1\s*:\s*(?!:)""", seg)
    if m:
        return 'key:' + m.group(2)
    if re.search(r'(===|!==|==|!=)\s*$', seg) or re.search(r'\bcase\s*$', seg):
        return 'compare'
    if opener == '(':
        fn = re.search(r'([A-Za-z_$][\w$.]*)\($', before[-60:])
        if fn:
            if fn.group(1).startswith('console.'):
                return 'dev-log'
            name = fn.group(1).split('.')[-1]
            if name in ('indexOf', 'includes', 'startsWith', 'endsWith', 'test', 'match', 'has', 'split'):
                return 'compare'
            return 'arg:' + name
    if opener in (',', ''):
        q = match_open(before)
        head = before[:q + 1]
        fn = re.search(r'([A-Za-z_$][\w$.]*)\($', head[-60:])
        if fn:
            if fn.group(1).startswith('console.'):
                return 'dev-log'
            name = fn.group(1).split('.')[-1]
            if name == 'h':
                tg = re.match(r"""\s*['\"]([a-z0-9]+)['\"]""", pre[q + 1:])
                if tg:
                    return 'child:' + tg.group(1)
                return 'child:?'
            return 'arg:' + name
    m2 = re.search(r'([\w$.\[\]\'"]+)\s*=\s*$', seg)
    if m2:
        return 'assign:' + re.sub(r"[\[\]'\"]", '', m2.group(1).split('.')[-1])
    if re.search(r'\breturn\s*$', seg):
        return 'return'
    if re.search(r'[?:]\s*$', seg):
        return 'ternary'
    return 'other'


CONNECT = re.compile(r'^\s*\+\s*(?:[A-Za-z_$][\w$.]*(?:\[[^\]]*\])?(?:\([^()]*\))?\s*\+\s*)?$')


AI_KEYS = {'additionalContext', 'permissionDecisionReason', 'systemMessage', 'stopReason'}


class PyVis(ast.NodeVisitor):
    def __init__(self, rel):
        self.rel = rel
        self.rows = []
        self.doc_ids = set()

    def mark_docstrings(self, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                self.doc_ids.add(id(node.value))

    def compose(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            return ''.join(self.compose(v) if isinstance(v, ast.Constant) else '{}' for v in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self.compose(node.left) + self.compose(node.right)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            return self.compose(node.left)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'format':
            return self.compose(node.func.value)
        return '{}'

    def is_str(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return True
        if isinstance(node, ast.JoinedStr):
            return True
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            return self.is_str(node.left) or (isinstance(node.op, ast.Add) and self.is_str(node.right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'format':
            return self.is_str(node.func.value)
        return False

    def emit(self, node, usage):
        if id(node) in self.doc_ids:
            return
        text = self.compose(node)
        if HANGUL.search(text):
            self.rows.append((self.rel, node.lineno, node.col_offset + 1, usage, text))

    def vis(self, node, usage):
        if self.is_str(node):
            self.emit(node, usage)
        else:
            self.visit(node)

    def visit_Dict(self, node):
        for k, v in zip(node.keys, node.values):
            kname = k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else None
            if k is not None:
                self.vis(k, 'dictkey')
            u = ('py-ai:' if kname in AI_KEYS else 'py:') + (kname or 'dictval')
            self.vis(v, u)

    def visit_Call(self, node):
        fn = node.func.attr if isinstance(node.func, ast.Attribute) else (node.func.id if isinstance(node.func, ast.Name) else '')
        base = node.func.value.id if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) else ''
        if fn == 'print' or base in ('log', 'logger', 'logging') or fn in ('warning', 'debug', 'exception'):
            for a in node.args:
                self.vis(a, 'dev-log')
            return
        if base == 're' or fn in ('startswith', 'endswith', 'split', 'find', 'index', 'count', 'replace'):
            for a in node.args:
                self.vis(a, 'regex' if base == 're' else 'compare')
            return
        self.visit(node.func)
        for a in node.args:
            self.vis(a, 'py:arg:' + fn)
        for kw in node.keywords:
            self.vis(kw.value, 'py:kw:' + (kw.arg or '**'))

    def visit_Compare(self, node):
        for c in [node.left] + node.comparators:
            self.vis(c, 'compare')

    def visit_Assign(self, node):
        name = node.targets[0].id if node.targets and isinstance(node.targets[0], ast.Name) else ''
        self.vis(node.value, 'py:assign:' + name)

    def visit_Return(self, node):
        if node.value is not None:
            self.vis(node.value, 'py:return')

    def visit_Raise(self, node):
        if isinstance(node.exc, ast.Call):
            for a in node.exc.args:
                self.vis(a, 'py:raise')
        elif node.exc is not None:
            self.visit(node.exc)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            self.emit(node, 'py:other')

    def visit_JoinedStr(self, node):
        self.emit(node, 'py:other')

    def visit_BinOp(self, node):
        if self.is_str(node):
            self.emit(node, 'py:other')
        else:
            self.generic_visit(node)

    def visit_Subscript(self, node):
        self.visit(node.value)
        if not isinstance(node.slice, ast.Constant):
            self.visit(node.slice)

    def visit_Tuple(self, node):
        for e in node.elts:
            self.vis(e, 'py:tuple')

    def visit_List(self, node):
        for e in node.elts:
            self.vis(e, 'py:list')




# ================================================================ 설정
CONSOLE = 'plugins/harness/console'
STATIC = CONSOLE + '/static'
# Cozy 테마 CSS. 있는 것만 본다.
CSS_TARGETS = ['cozy-base.css', 'theme-post.css', 'tokens.css', 'ui.css', 'post-pipeline.css']
# app.css·trouble.css·attach.css 는 Sauce 전용이라 규칙 적용 범위 밖이다(UI_RULES.md 적용 범위, 2026-11-19 사용자 결정).
CSS_EXCLUDED = {'app.css': 'Sauce 전용', 'trouble.css': 'Sauce 전용', 'attach.css': 'Sauce 전용'}
TOKEN_CSS = 'tokens.css'
COMPONENT_CSS = 'ui.css'
COMPONENT_JS = 'ui.js'
JS_SKIP_PREFIX = (STATIC + '/post/',)  # 사무실 장면 그림 번들
# 화면이 아니라 훅·AI·개발자에게 가는 글이 대부분인 파이썬 파일(말투 규칙에서 뺀다)
PY_NON_SCREEN = {
    'hooks_api.py': '훅 스크립트와 AI 에게 가는 응답',
    'handoff.py': 'AI 에게 주는 인계 글',
    'statusline_wrap.py': '로그',
    'analysis.py': 'AI 에게 보내는 지시문',
    'session_start_hook.py': 'AI 에게 주는 시작 점검 글',
    'hook_post.py': '훅 응답',
    'bypass_filter.py': '개발자용',
    'secrets_mask.py': '개발자용',
    'standards_scan.py': '개발자용',
    'flows.py': 'workflow.json 검증 오류(개발자용)',
}
# 파이썬에서 화면 문구로 보는 키(말투·엠대시 판정). 다른 usage 는 용어 규칙(R-COPY-3/4)에만 쓴다.
PY_SCREEN_KEYS = {'error', 'msg', 'message', 'detail', 'text', 'label', 'title', 'hint',
                  'summary', 'cause', 'solution', 'symptom', 'fix', 'note', 'reason'}
# 렌더 규칙(실측) 목록 대역: checker/tests/console_ui/ 에 RULES 상수가 없을 때 쓴다.
RENDER_RULES = ['R-TOKEN-3', 'R-TYPE-2', 'R-LAYOUT-2', 'R-LAYOUT-3', 'R-LAYOUT-4', 'R-LAYOUT-6', 'R-LAYOUT-7',
                'R-BTN-3', 'R-BTN-4', 'R-BTN-5', 'R-CHIP-1', 'R-BADGE-1', 'R-A11Y-1', 'R-DIALOG-2']
HUMAN_RULES = set()
META_RULES = {'R-META-1', 'R-META-2'}
STATIC_RULES = ['R-TOKEN-1', 'R-TOKEN-2', 'R-SPACE-1', 'R-TYPE-1', 'R-SHAPE-1', 'R-LAYOUT-1', 'R-LAYOUT-5',
                'R-BTN-1', 'R-BTN-2', 'R-BTN-6', 'R-STATE-1', 'R-STATE-2', 'R-FORM-1', 'R-FEEDBACK-1',
                'R-DIALOG-1', 'R-COPY-1', 'R-COPY-2', 'R-COPY-3', 'R-COPY-4', 'R-COPY-5']
ALL_RULES = STATIC_RULES + sorted(META_RULES)
WARN_ONLY_DEFAULT = {'R-LAYOUT-1'}  # --strict-layout 이면 실패로 센다

NON_VISIBLE = {'compare', 'regex', 'dictkey', 'dev-log'}
# 화면에 안 보이는 속성 키(JS)
NONVIS_KEYS = {'class', 'className', 'cls', 'type', 'id', 'href', 'src', 'name', 'value', 'for', 'rel', 'target',
               'kind', 'style', 'tag', 'role', 'method', 'mode', 'key', 'icon', 'action', 'dataset', 'min', 'max',
               'pattern', 'accept', 'autocomplete', 'inputmode', 'viewBox', 'd', 'fill', 'stroke', 'transform'}
# 사용자가 AI 에게 보내는 말을 입력칸에 채우거나 보내는 함수들(UI_RULES R-COPY-1 예외)
AI_FUNCS = {'sendFollow', 'composer', 'startNew', 'kitStartNew', 'sendToAI'}


class V(collections.namedtuple('V', 'file line rule msg level')):
    __slots__ = ()


def vio(file, line, rule, msg, level='error'):
    return V(file, line, rule, msg, level)


# ================================================================ 예외 주석
ALLOW_RE = re.compile(r'ui-allow\s+(R-[A-Z0-9]+-\d+)\s*(?::\s*(.*?))?\s*(?:\*/|-->|$)')


def find_allows(text):
    out = []
    for i, ln in enumerate(text.split('\n'), 1):
        for m in ALLOW_RE.finditer(ln):
            pre = ln[:m.start()]
            if not re.search(r'(/\*|//|#|<!--)\s*$', pre):
                continue
            out.append((i, m.group(1), (m.group(2) or '').strip()))
    return out


# ================================================================ CSS 파서
CSS_CONTAINERS = ('@media', '@supports', '@container', '@layer', '@document', '@scope', '@starting-style')


class Rule(object):
    __slots__ = ('selector', 'ats', 'line', 'decls', 'kind', 'in_kf')

    def __init__(self, selector, ats, line, kind, in_kf):
        self.selector, self.ats, self.line, self.kind, self.in_kf = selector, ats, line, kind, in_kf
        self.decls = []


def strip_css_comments(s):
    return re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group(0)), s, flags=re.S)


def parse_css(text):
    """(rules, atrules). atrules = [(prelude, line)] (@media 등). rule.kind: rule | leaf(@font-face 등)."""
    s = strip_css_comments(text)
    rules, atrules, stack = [], [], []
    buf, line, paren, quote, buf_line = '', 1, 0, None, 1
    for ch in s:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
            if ch == '\n':
                line += 1
            continue
        if ch in '"\'':
            quote = ch
            buf += ch
            if not buf.strip():
                buf_line = line
            continue
        if ch == '(':
            paren += 1
        elif ch == ')':
            paren -= 1
        if paren > 0:
            buf += ch
            if ch == '\n':
                line += 1
            continue
        if ch == '{':
            prelude = ' '.join(buf.split())
            ats = tuple(e['prelude'] for e in stack if e['kind'] == 'container')
            in_kf = any('keyframes' in a for a in ats)
            if prelude.startswith('@'):
                name = prelude.split()[0].split('(')[0].lower()
                if name in CSS_CONTAINERS or 'keyframes' in name:
                    stack.append({'kind': 'container', 'prelude': prelude, 'rule': None})
                    atrules.append((prelude, buf_line))
                else:
                    r = Rule(prelude, ats, buf_line, 'leaf', in_kf)
                    stack.append({'kind': 'leaf', 'prelude': prelude, 'rule': r})
            else:
                sel = prelude
                parent = next((e for e in reversed(stack) if e['kind'] == 'rule'), None)
                if parent is not None:
                    sel = parent['rule'].selector + ' ' + sel.replace('&', parent['rule'].selector)
                r = Rule(sel, ats, buf_line, 'rule', in_kf)
                stack.append({'kind': 'rule', 'prelude': prelude, 'rule': r})
            buf = ''
        elif ch in ';}':
            t = buf.strip()
            if t and stack and stack[-1]['kind'] in ('rule', 'leaf') and ':' in t:
                prop, _, val = t.partition(':')
                stack[-1]['rule'].decls.append((prop.strip().lower(), ' '.join(val.split()), buf_line))
            buf = ''
            if ch == '}' and stack:
                e = stack.pop()
                if e['rule'] is not None:
                    rules.append(e['rule'])
        else:
            if not buf.strip() and not ch.isspace():
                buf_line = line
            buf += ch
        if ch == '\n':
            line += 1
    rules.sort(key=lambda r: r.line)
    return rules, atrules


def split_ws(v):
    out, d, cur = [], 0, ''
    for ch in v:
        if ch == '(':
            d += 1
        elif ch == ')':
            d -= 1
        if ch.isspace() and d == 0:
            if cur:
                out.append(cur)
                cur = ''
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def split_commas(v):
    out, d, cur = [], 0, ''
    for ch in v:
        if ch == '(':
            d += 1
        elif ch == ')':
            d -= 1
        if ch == ',' and d == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


# ---- 색
NAMED = set("""aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple red rebeccapurple rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen""".split())
NAMED_PROPS = re.compile(r'^(color|background(-color|-image)?|border(-[a-z]+)*|outline(-color)?|box-shadow|text-shadow|fill|stroke|caret-color|accent-color|scrollbar-color|text-decoration(-color)?|column-rule(-color)?|-webkit-text-stroke(-color)?|-webkit-tap-highlight-color|text-emphasis-color)$')
HEX = r'#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])'
COLOR_FUNC = re.compile(r'\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(')


def _mask_nonvalue(v):
    def blank(m):
        return ' ' * len(m.group(0))
    v = re.sub(r'url\((?:"[^"]*"|\'[^\']*\'|[^)]*)\)', blank, v)
    v = re.sub(r'"[^"]*"|\'[^\']*\'', blank, v)
    v = re.sub(r'var\(\s*--[\w-]+', blank, v)
    return v


def color_literals(prop, value):
    v = _mask_nonvalue(value)
    res, used = [], [False] * len(v)
    for m in COLOR_FUNC.finditer(v):
        d, i = 0, m.end() - 1
        while i < len(v):
            if v[i] == '(':
                d += 1
            elif v[i] == ')':
                d -= 1
                if d == 0:
                    break
            i += 1
        res.append(value[m.start():i + 1])
        for k in range(m.start(), min(i + 1, len(v))):
            used[k] = True
    for m in re.finditer(HEX, v):
        if not used[m.start()]:
            res.append(m.group(0))
    if NAMED_PROPS.match(prop):
        for m in re.finditer(r'(?<![\w#.-])([a-zA-Z]+)(?![\w(-])', v):
            if not used[m.start()] and m.group(1).lower() in NAMED:
                res.append(m.group(1))
    return res


def norm_color(lit):
    l = lit.strip().lower()
    if l.startswith('#'):
        h = l[1:]
        if len(h) in (3, 4):
            h = ''.join(c * 2 for c in h)
        if len(h) == 8 and h.endswith('ff'):
            h = h[:6]
        return '#' + h
    return re.sub(r'\s+', '', l)


# ---- 값 판정
PXLIKE = re.compile(r'(?<![\w.-])-?(\d*\.?\d+)(px|rem|em|pt|vh|vw|ch)\b')
SPACE_PROP = re.compile(r'^(margin|padding)(-(top|right|bottom|left|inline|block)(-(start|end))?)?$|^(gap|row-gap|column-gap|top|right|bottom|left)$|^inset(-(inline|block)(-(start|end))?)?$')
RADIUS_PROP = re.compile(r'^border-((top|bottom)-(left|right)|(start|end)-(start|end))-radius$|^border-radius$')
GLOBAL_KW = {'inherit', 'initial', 'unset', 'revert', 'revert-layer'}


def bad_px(part):
    """토큰 밖 단위 값(0 제외)이 들어 있으면 그 값."""
    for m in PXLIKE.finditer(part):
        if float(m.group(1)) != 0:
            return m.group(0)
    return None


def space_bad(value):
    bad = []
    for p in split_ws(re.sub(r'\s*!important', '', value)):
        pl = p.lower()
        if pl in ('0', 'auto', 'none') or pl in GLOBAL_KW or re.fullmatch(r'-?[\d.]+%', pl):
            continue
        if re.fullmatch(r'-?[\d.]+', pl) and float(pl) == 0:
            continue
        b = bad_px(pl)
        if b:
            bad.append(p)
    return bad


def var_only_bad(value, extra_ok=()):
    """var(...)·전역 키워드·0 만 허용. 아니면 어긴 조각."""
    bad = []
    for p in split_ws(re.sub(r'\s*!important', '', value).replace('/', ' / ')):
        pl = p.lower()
        if pl in GLOBAL_KW or pl in ('0', '/') or pl in extra_ok:
            continue
        if pl.startswith('var(') and not bad_px(pl):
            continue
        if pl.startswith(('calc(', 'min(', 'max(', 'clamp(')) and 'var(' in pl and not bad_px(pl):
            continue
        bad.append(p)
    return bad


def strip_not(sel):
    prev = None
    while prev != sel:
        prev = sel
        sel = re.sub(r':not\([^()]*\)', '', sel)
    return sel


DISABLED_SEL = re.compile(r':disabled|\[disabled\]|\[aria-disabled|\.(is-)?disabled\b')
SELECT_CLASS = re.compile(r'\.(on|is-on|active|is-active|selected|is-selected|current|is-current)(?![\w-])')
ARIA_SEL = re.compile(r'\[aria-(pressed|selected|current|checked|expanded)')
STATE_ROLES = {'success', 'warning', 'danger', 'info', 'unknown'}
ROLE_RE = re.compile(r'^--c-(primary|secondary|success|warning|danger|neutral|info|unknown)-([\w-]+)$')


def focus_within_alt(sel, rules):
    """같은 파일에 조상 class·id 의 :focus-within 규칙이 있으면 대체가 있다고 본다."""
    parts = [p for p in re.split(r',', sel) if p.strip()]
    for part in parts:
        toks = [t for t in part.split() if re.match(r'^[.#][\w-]+', t)]
        names = set(re.match(r'^[.#][\w-]+', t).group(0) for t in toks)
        if not names:
            continue
        for r in rules:
            if ':focus-within' in r.selector and any(n in r.selector for n in names):
                return True
    return False


def scan_css(rel, text, strict_layout=False):
    base = rel.rsplit('/', 1)[-1]
    is_tokens = base == TOKEN_CSS
    is_ui = base == COMPONENT_CSS
    out = []
    rules, atrules = parse_css(text)
    for prelude, ln in atrules:
        if prelude.lower().startswith('@media'):
            for m in re.finditer(r'(\d*\.?\d+)\s*(px|rem|em)\b', prelude):
                if not (m.group(2) == 'px' and float(m.group(1)) in (1024.0, 768.0)):
                    out.append(vio(rel, ln, 'R-LAYOUT-5', '@media 값 %s%s: 브레이크포인트는 1024px·768px 둘뿐' % (m.group(1), m.group(2))))
    for r in rules:
        if r.kind == 'leaf':
            continue
        sel = r.selector
        sel_nn = strip_not(sel)
        has_aria = bool(ARIA_SEL.search(sel))
        m = SELECT_CLASS.search(sel)
        if m and not has_aria and not r.in_kf:
            out.append(vio(rel, r.line, 'R-STATE-1', '선택 상태를 class(.%s)로만 표시: %s. aria-pressed/selected/current/checked 로 표시' % (m.group(1), sel[:70])))
        declmap = dict((p, v) for p, v, _ in r.decls)
        for prop, val, ln in r.decls:
            v = re.sub(r'\s*!important', '', val).strip()
            # R-TOKEN-1
            if prop.startswith('--'):
                if not is_tokens:
                    for lit in color_literals('color', val):
                        out.append(vio(rel, ln, 'R-TOKEN-1', '토큰 정의 밖 색 리터럴 %s (%s)' % (lit, prop)))
            else:
                for lit in color_literals(prop, val):
                    out.append(vio(rel, ln, 'R-TOKEN-1', '색 리터럴 %s (%s). 역할 토큰으로' % (lit, prop)))
            # R-SPACE-1
            if SPACE_PROP.match(prop):
                bad = space_bad(val)
                if bad:
                    out.append(vio(rel, ln, 'R-SPACE-1', '%s: %s. 여백은 --s-* 토큰만(4px 스케일)' % (prop, ' '.join(bad))))
            # R-TYPE-1
            if prop in ('font-size', 'font-weight', 'line-height'):
                bad = var_only_bad(val)
                if bad:
                    out.append(vio(rel, ln, 'R-TYPE-1', '%s 리터럴 %s. --t-* 토큰으로' % (prop, ' '.join(bad))))
            elif prop == 'font':
                bad = var_only_bad(val)
                if bad:
                    out.append(vio(rel, ln, 'R-TYPE-1', 'font 줄임 속성 리터럴 %s. --t-* 토큰으로' % ' '.join(bad)[:50]))
            # R-SHAPE-1
            if RADIUS_PROP.match(prop):
                bad = var_only_bad(val)
                if bad:
                    out.append(vio(rel, ln, 'R-SHAPE-1', '%s 리터럴 %s. --r-* 토큰으로' % (prop, ' '.join(bad))))
            elif prop == 'box-shadow':
                badi = [it for it in split_commas(v) if not (it.lower() in ('none',) or it.lower() in GLOBAL_KW or re.fullmatch(r'var\(--[\w-]+\)', it))]
                if badi:
                    out.append(vio(rel, ln, 'R-SHAPE-1', 'box-shadow 리터럴 %s. --sh-card/--sh-pop/--sh-btn 만' % badi[0][:40]))
            # R-LAYOUT-1
            if prop == 'display' and re.fullmatch(r'(inline-)?(flex|grid)', v.lower()) and not is_ui:
                out.append(vio(rel, ln, 'R-LAYOUT-1', 'display:%s 를 컴포넌트 CSS(ui.css) 밖에서 정의: %s' % (v, sel[:60]),
                               'error' if strict_layout else 'warn'))
            # R-BTN-2: 비활성을 opacity 로
            if prop == 'opacity' and DISABLED_SEL.search(sel_nn) and v not in ('1', '1.0'):
                out.append(vio(rel, ln, 'R-BTN-2', '비활성을 opacity:%s 로 표현: %s. --c-disabled-* 토큰으로' % (v, sel[:60])))
            # R-STATE-2
            if (prop == 'outline' and (v.lower() in ('none', '0', '0 none', 'none 0') or re.match(r'^(none|0)\b', v.lower()))) \
                    or (prop == 'outline-style' and v.lower() == 'none') or (prop == 'outline-width' and v in ('0', '0px')):
                if not re.search(r':focus:not\(:focus-visible\)', sel):
                    alt = False
                    for p2, v2, _ in r.decls:
                        if p2 == 'box-shadow' and v2.lower() not in ('none', ''):
                            alt = True
                        if (p2.startswith('border') and v2.lower() not in ('none', '0', '')) or (p2 == 'outline-color'):
                            alt = True
                    if not alt:
                        alt = focus_within_alt(sel, rules)
                    if not alt:
                        out.append(vio(rel, ln, 'R-STATE-2', '대체 없는 outline:%s: %s. 같은 규칙 안에 box-shadow·테두리 등 고리를 둔다' % (v, sel[:60])))
            # R-FORM-1: placeholder 색
            if prop == 'color' and '::placeholder' in sel and v.replace(' ', '') != 'var(--c-neutral-fg-muted)':
                out.append(vio(rel, ln, 'R-FORM-1', 'placeholder 글자색은 var(--c-neutral-fg-muted) (지금 %s)' % v[:40]))
    return out


def css_scoped_checks(css_sources):
    """파일을 넘나드는 CSS 검사: R-STATE-1 중복 선택자, R-TOKEN-2 역할 색 중복."""
    out = []
    seen = {}
    tokvals = collections.defaultdict(list)   # (scope, value) -> [(role, name, rel, line)]
    for rel, text in css_sources:
        rules, _ = parse_css(text)
        for r in rules:
            if r.kind == 'leaf':
                continue
            if not r.in_kf:
                key = (r.ats, ' '.join(r.selector.split()))
                props = set(p for p, _, _ in r.decls)
                if key in seen:
                    overlap = sorted(props & seen[key][2])
                    if overlap:
                        out.append(vio(rel, r.line, 'R-STATE-1', '같은 선택자 중복 정의: %s (앞 정의 %s:%d 와 같은 속성 %s)' % (r.selector[:60], seen[key][0], seen[key][1], ','.join(overlap[:3]))))
                    seen[key][2].update(props)
                else:
                    seen[key] = [rel, r.line, set(props)]
            scope = 'dark' if 'dark' in (r.selector + ' '.join(r.ats)).lower() else 'light'
            for prop, val, ln in r.decls:
                m = ROLE_RE.match(prop)
                if not m or m.group(2) not in ('fill', 'soft', 'line'):
                    continue  # 비교 대상은 -fill·-soft·-line 뿐(-fg·-on·-hover 등은 역할끼리 나눠 써도 된다)
                lits = color_literals('color', val)
                if len(lits) == 1 and norm_color(lits[0]) == norm_color(val.strip()):
                    tokvals[(scope, norm_color(val))].append((m.group(1), prop, rel, ln))
    for (scope, value), items in tokvals.items():
        roles = sorted(set(i[0] for i in items))
        if len(roles) > 1:
            done = False
            for k, it in enumerate(items):
                for first in items[:k]:
                    # primary·secondary·neutral 끼리는 나눠 써도 되고, 상태 역할이 낀 쌍만 실패
                    if it[0] != first[0] and (it[0] in STATE_ROLES or first[0] in STATE_ROLES):
                        out.append(vio(it[2], it[3], 'R-TOKEN-2', '%s 가 %s 와 같은 색(%s, %s): 상태 역할이 한 색을 나눠 씀' % (it[1], first[1], value, scope)))
                        done = True
                        break
                if done:
                    break
    return out


# ================================================================ JS 도구
def mask_js_comments(src):
    """주석을 공백으로 가린다(문자열·정규식 리터럴·줄 수는 그대로)."""
    out = list(src)
    n, i, prev = len(src), 0, ''
    while i < n:
        c = src[i]
        nx = src[i + 1] if i + 1 < n else ''
        if c in '\'"':
            j = i + 1
            while j < n and src[j] != c and src[j] != '\n':
                j += 2 if src[j] == '\\' else 1
            i, prev = j + 1, 'S'
            continue
        if c == '`':
            j = i + 1
            while j < n and src[j] != '`':
                j += 2 if src[j] == '\\' else 1
            i, prev = j + 1, 'S'
            continue
        if c == '/' and nx == '/':
            j = src.find('\n', i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = ' '
            i = j
            continue
        if c == '/' and nx == '*':
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != '\n':
                    out[k] = ' '
            i = j
            continue
        if c == '/' and prev in ('', '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^'):
            j, incls = i + 1, False
            while j < n and src[j] != '\n':
                ch = src[j]
                if ch == '\\':
                    j += 2
                    continue
                if ch == '[':
                    incls = True
                elif ch == ']':
                    incls = False
                elif ch == '/' and not incls:
                    break
                j += 1
            if j < n and src[j] == '/':
                i, prev = j + 1, 'R'
                continue
        if not c.isspace():
            prev = 'a' if (c.isalnum() or c in '_$') else c
        i += 1
    return ''.join(out)


class Call(object):
    __slots__ = ('name', 'tag', 'start', 'open', 'close', 'parents', 'args')


def find_calls(mask):
    """함수 호출 목록. name 은 점 앞을 뗀 마지막 이름, h('태그') 면 tag."""
    calls, stack = [], []
    n, i, prev = len(mask), 0, ''
    while i < n:
        c = mask[i]
        if c in '\'"':
            j = i + 1
            while j < n and mask[j] != c and mask[j] != '\n':
                j += 2 if mask[j] == '\\' else 1
            i, prev = j + 1, 'S'
            continue
        if c == '`':
            j = i + 1
            while j < n and mask[j] != '`':
                j += 2 if mask[j] == '\\' else 1
            i, prev = j + 1, 'S'
            continue
        if c == '/' and prev in ('', '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^'):
            j, incls = i + 1, False
            while j < n and mask[j] != '\n':
                ch = mask[j]
                if ch == '\\':
                    j += 2
                    continue
                if ch == '[':
                    incls = True
                elif ch == ']':
                    incls = False
                elif ch == '/' and not incls:
                    break
                j += 1
            if j < n and mask[j] == '/':
                i, prev = j + 1, 'R'
                continue
        if c == '(':
            m = re.search(r'([A-Za-z_$][\w$.]*)$', mask[max(0, i - 80):i])
            cl = Call()
            cl.name = m.group(1).split('.')[-1] if m else None
            cl.start = i - len(m.group(1)) if m else i
            cl.open = i
            cl.tag = None
            if cl.name == 'h':
                t = re.match(r'\s*([\'"`])([A-Za-z][\w-]*)\1', mask[i + 1:i + 60])
                if t:
                    cl.tag = t.group(2)
            cl.parents = [(e.name, e.tag) for e in stack if isinstance(e, Call)]
            stack.append(cl)
        elif c in '[{':
            stack.append(c)
        elif c in ')]}':
            if stack:
                e = stack.pop()
                if isinstance(e, Call):
                    e.close = i
                    e.args = mask[e.open + 1:i]
                    calls.append(e)
        if not c.isspace():
            prev = 'a' if (c.isalnum() or c in '_$') else c
        i += 1
    return calls


def split_args(text):
    """최상위 쉼표로 가른 [(조각, 시작 offset)]."""
    out, d, cur, start = [], 0, '', 0
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in '\'"`':
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == '\\' else 1
            cur += text[i:j + 1]
            i = j + 1
            continue
        if c in '([{':
            d += 1
        elif c in ')]}':
            d -= 1
        if c == ',' and d == 0:
            out.append((cur, start))
            cur, start = '', i + 1
        else:
            cur += c
        i += 1
    if cur.strip():
        out.append((cur, start))
    return out


STR_RE = re.compile(r"""(['"`])((?:\\.|(?!\1)[^\\\n])*)\1""")


def line_index(text):
    return [0] + [m.end() for m in re.finditer(r'\n', text)]


def line_at(idx, pos):
    return bisect.bisect_right(idx, pos)


def js_rows(src, rel):
    """문자열 조각: (rel, line, col, usage, text). 한글이나 엠대시가 든 것만."""
    toks = js_tokens(src)
    idx = line_index(src)
    merged, i = [], 0
    while i < len(toks):
        s, e, text, kind = toks[i]
        if kind == 'regex':
            i += 1
            continue
        end, j = e, i + 1
        while j < len(toks) and toks[j][3] != 'regex':
            gap = src[end:toks[j][0]]
            if CONNECT.match(gap):
                text += ('{}' if gap.count('+') >= 2 else '') + toks[j][2]
                end = toks[j][1]
                j += 1
            else:
                break
        merged.append((s, end, text, kind))
        i = j
    rows = []
    for s, e, text, kind in merged:
        if not (HANGUL.search(text) or '—' in text):
            continue
        ln = line_at(idx, s)
        rows.append((rel, ln, s - idx[ln - 1] + 1, back_context(src, s), text))
    return rows


def html_rows(src, rel):
    rows = []
    for m in re.finditer(r'>([^<>]*[가-힣—][^<>]*)<', src):
        pre = src[:m.start()]
        if pre.rfind('<!--') > pre.rfind('-->'):
            continue
        rows.append((rel, src.count('\n', 0, m.start(1)) + 1, 0, 'html:text', m.group(1).strip()))
    for m in re.finditer(r'\b(title|aria-label|placeholder|alt)="([^"]*[가-힣—][^"]*)"', src):
        rows.append((rel, src.count('\n', 0, m.start(2)) + 1, 0, 'key:' + m.group(1), m.group(2)))
    return rows


def py_rows(text, rel):
    tree = ast.parse(text)
    v = PyVis(rel)
    v.mark_docstrings(tree)
    v.visit(tree)
    out = []
    lines = text.split('\n')
    for r in v.rows:
        # 콘솔이 Claude Code 에 돌려주는 허가 응답({"behavior": ...,"message": ...})의 글은 AI 가 읽는다
        if r[3] == 'py:message' and '"behavior"' in lines[r[1] - 1]:
            continue
        # AI 에게 줄 지시문을 쌓는 줄(lines.append(...) 등)
        if r[3] == 'py:arg:append' and re.search(r'\b(lines|ctx|context|prompt|parts)\.append\(', lines[r[1] - 1]):
            continue
        out.append(r)
    # '—' 만 있는 문자열은 HANGUL 필터에 걸려 빠지므로 따로 모은다(빈 값 표시)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and '—' in node.value and not HANGUL.search(node.value) \
                and id(node) not in v.doc_ids:
            out.append((rel, node.lineno, node.col_offset + 1, 'py:other', node.value))
    return out


# ================================================================ 문구 규칙
def visible_js_usage(usage):
    if usage in NON_VISIBLE or usage.startswith('dev-log'):
        return False
    if usage.startswith('key:'):
        k = usage[4:]
        if k in NONVIS_KEYS or k.startswith('data-') or k.startswith('on'):
            return False
    if usage.startswith('arg:') and usage[4:] in AI_FUNCS:
        return False
    if usage.startswith('assign:') and usage[7:] in ('value', 'className', 'id', 'href', 'src', 'type'):
        return False
    return True


def effective_text(usage, text):
    """사용자 말투 초안·예시를 뺀 화면 글. 전부 빠지면 ''."""
    if usage in ('key:placeholder',):
        text = text.split('예:')[0]
    if re.search(r'[.!?…:]\s+$', text) and usage in ('other', 'ternary', 'return') or re.search(r'(싶어|거야|해|줘)[.!?]?\s+$', text):
        return ''  # 입력칸에 미리 채우는 사용자 말 초안(끝에 공백을 둬 이어 쓰게 함)
    return text


COPY_BANS_ALL = [
    (re.compile(r'새로\s?고침'), '"새로 고침" 대신 "다시 확인하기"'),
    (re.compile(r'다시 불러오기'), '"다시 불러오기" 대신 "다시 확인하기"'),
    (re.compile(r'다시 읽기'), '"다시 읽기" 대신 "다시 확인하기"'),
    (re.compile(r'다시 하기'), '"다시 하기" 대신 "다시 시도하기"'),
    (re.compile(r'그만두기'), '"그만두기" 대신 "취소하기"'),
    (re.compile(r'(?<![가-힣])더 보기'), '"더 보기" 대신 "자세히 보기"'),
    (re.compile(r'전체 보기'), '"전체 보기" 대신 "자세히 보기"'),
    (re.compile(r'뽑'), '"뽑다"(고객 양식 파일로 만들기 뜻) 대신 "내보내기"'),
]
COPY_BANS_BUTTON = [
    (re.compile(r'나중에'), '"나중에" 대신 "닫기"'),
    (re.compile(r'중단'), '"중단" 대신 "취소하기"'),
    (re.compile(r'거부'), '"거부" 대신 "거절하기"'),
    (re.compile(r'하지 않기'), '"하지 않기" 대신 "거절하기"'),
]
TERMS = [
    # (regex, 빼는 문맥 regex 또는 None, 설명)
    (re.compile(r'(?<![가-힣])판(?:(?:이|을|은|과|의|으로|도|에|만)(?![가-힣]))?(?![가-힣])'),
     re.compile(r'대화 판|입력 판|순서 판|밝은 판|한 판'), '"판"(버전 뜻) 대신 "버전"'),
    (re.compile(r'단추'), None, '"단추" 대신 "버튼"'),
    (re.compile(r'합치|합쳐|합친|합쳤|병합'), re.compile(r'합쳐서 20MB|합친 한 값|합쳐 읽|합쳐 보'), '합치기·병합 대신 "머지"(PR 머지 뜻일 때)'),
    (re.compile(r'갈래'), None, '"갈래"(플로우 뜻) 대신 "플로우"'),
    (re.compile(r'갈라서 이어|갈라 이어'), None, '"갈라서 이어 가기" 대신 "포크"'),
    (re.compile(r'기억 ?\{|기억과 한도|기억 사용량|기억을 요약|기억 요약|세션 기억|단계 · 기억|^기억$'), re.compile(r'기억 \{\}%'),
     '"기억"(대화 컨텍스트 뜻) 대신 "컨텍스트". 사용량 표시는 %를 알면 링 + 숫자(읽는 이름 「기억 31%」), 토큰 수만 알면 「기억 3만」 글자라 뺀다(2026-11-28 사용자 결정, design studio v5 R18~R20 · R-RING-1)'),
    (re.compile(r'감싸개'), None, '"감싸개" 대신 "래퍼"'),
    (re.compile(r'보조 AI|보조 에이전트'), None, '"보조 AI" 대신 "서브에이전트"'),
    (re.compile(r'낱말'), None, '"낱말" 대신 "키워드"'),
    (re.compile(r'검토 요청'), None, '"검토 요청"(PR 뜻) 대신 "PR"'),
]
RE_TURN = re.compile(r'내\s?차례')
# 2026-11-30 사용자 결정(N1·N2): 오늘 화면 패널 이름이 「내 차례」 다. 이 이름을 그대로 쓴 승인된 문구만 통과시킨다.
TURN_NAME_COPY = {'내 차례', '내 차례 메모', '내 차례 메모로 돌아가기', '내 차례 보기', '내 차례가 있어요', '지금은 내 차례가 없어요.'}
RE_BTN_NORM = re.compile(r'(\s*\([^()]*\)|\s*\{\}|[\s\d…·.]+)+$')

FEED_LOAD = re.compile(r'불러오는 중')
FEED_ERR = re.compile(r'(불러오지|읽지|가져오지) 못했|실패했어요|오류가 (났|발생)')
FEED_EMPTY = re.compile(r'(이|가) 없어요|비어 있어요|보여 줄 .{0,10}없어요')
SELECT_CLASS_NAMES = {'on', 'is-on', 'active', 'is-active', 'selected', 'is-selected', 'current', 'is-current'}


BUTTON_VARIANTS = {'primary', 'secondary', 'success', 'danger'}
FEEDBACK_COMPONENTS = {'EmptyState', 'Loading', 'ErrorState', 'Notice'}


def copy_checks(rel, rows, is_py=False, in_component=None, in_heading=None):
    """rows: [(rel, line, col, usage, text)] -> [V]. 화면 문구 규칙(R-COPY-1,3,4,5, R-FEEDBACK-1)."""
    out = []
    base = rel.rsplit('/', 1)[-1]
    for _, ln, col, usage, text in rows:
        if is_py:
            if usage in ('compare', 'regex', 'dictkey', 'dev-log') or usage.startswith('py-ai:'):
                continue
            if base in PY_NON_SCREEN:
                continue
            key = usage.split(':')[1] if usage.startswith('py:') and ':' in usage else ''
            screen_key = key in PY_SCREEN_KEYS
        else:
            if not visible_js_usage(usage):
                continue
            screen_key = True
        txt = effective_text(usage, text)
        # R-COPY-5
        if '—' in text and (not is_py or screen_key):
            out.append(vio(rel, ln, 'R-COPY-5', '화면 글에 엠대시(—): "%s". 쉼표·마침표·가운뎃점(·)으로' % text.strip()[:50]))
        if not txt or not HANGUL.search(txt):
            continue
        # R-COPY-1
        if screen_key and 'PROMPT' not in usage.upper() and '줘' not in txt:
            tone, why = classify(txt)
            if tone in ('반말', '합쇼체'):
                out.append(vio(rel, ln, 'R-COPY-1', '%s 글: "%s" (해요체로)' % (tone, txt.strip()[:50])))
        # R-COPY-3
        for rx, exc, msg in TERMS:
            for m in rx.finditer(txt):
                if exc and exc.search(txt[max(0, m.start() - 12):m.end() + 12]):
                    continue
                out.append(vio(rel, ln, 'R-COPY-3', '%s: "%s"' % (msg, txt.strip()[:50])))
                break
        # R-COPY-4
        if RE_TURN.search(txt) and txt.strip() not in TURN_NAME_COPY:
            out.append(vio(rel, ln, 'R-COPY-4', '"내 차례" 는 누구 차례인지 헷갈려요: "%s". 무엇이 필요한지 쓴다' % txt.strip()[:50]))
        # R-COPY-2 (버튼이 아닌 글에서는 뜻이 안 갈리는 말만)
        for rx, msg in COPY_BANS_ALL:
            if rx.search(txt):
                out.append(vio(rel, ln, 'R-COPY-2', '%s: "%s"' % (msg, txt.strip()[:50])))
                break
        # R-FEEDBACK-1: 빈·로딩·오류 문구를 직접 그림(컴포넌트 밖)
        if not is_py and base != COMPONENT_JS and not (in_component and in_component(ln, col)) and not (in_heading and in_heading(ln, col)) and (usage.startswith('child:') or usage in ('key:text', 'assign:textContent', 'assign:innerText')) and len(txt) <= 70:
            kind = '로딩' if FEED_LOAD.search(txt) else '오류' if FEED_ERR.search(txt) else '빈 상태' if FEED_EMPTY.search(txt) else None
            if kind:
                out.append(vio(rel, ln, 'R-FEEDBACK-1', '%s 문구를 컴포넌트 밖에서 직접 그림: "%s". EmptyState/Loading/ErrorState/Notice 로' % (kind, txt.strip()[:40])))
    return out


WORKFLOW_JSON = 'plugins/harness/workflow.json'
# workflow.json 에서 화면에 안 그리는 키(문서 설명, 근거 인용). 나머지 문자열은 화면에 나가므로 쓸 말 · 용어(R-COPY-2 · R-COPY-3)를 본다.
WORKFLOW_NON_SCREEN = {'doc', 'basis', 'quote', 'file', 'id', 'skill', 'helperSkill', 'kind', 'done', 'onlyIf', 'flow', 'version'}


def workflow_term_checks(rel, src, not_checked):
    """workflow.json 의 화면 문구에서 쓸 말(R-COPY-2) · 용어(R-COPY-3) · R-COPY-5 를 본다. 읽지 못하면 검사 불능으로 남긴다."""
    try:
        data = json.loads(src)
    except ValueError as e:
        not_checked['파일:' + rel] = 'JSON 을 읽지 못해 화면 문구를 못 봄(%s)' % e
        return []
    rows = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k not in WORKFLOW_NON_SCREEN:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            idx = src.find(json.dumps(o, ensure_ascii=False)[1:-1])
            rows.append((rel, src.count('\n', 0, idx) + 1 if idx >= 0 else 1, 0, 'key:text', o))
    walk(data)
    return [v for v in copy_checks(rel, rows, is_py=False) if v.rule in ('R-COPY-2', 'R-COPY-3', 'R-COPY-5')]


def top_positions(expr, targets):
    """깊이 0(괄호 밖, 문자열 밖)에 있는 targets 문자열의 시작 위치 목록(긴 것부터 맞춘다)."""
    out, d, i, n = [], 0, 0, len(expr)
    while i < n:
        c = expr[i]
        if c in '\'"`':
            j = i + 1
            while j < n and expr[j] != c:
                j += 2 if expr[j] == '\\' else 1
            i = j + 1
            continue
        if c in '([{':
            d += 1
        elif c in ')]}':
            d -= 1
        elif d == 0:
            for t in targets:
                if expr.startswith(t, i):
                    out.append((i, t))
                    i += len(t) - 1
                    break
        i += 1
    return out


def label_candidates(expr):
    """라벨 식 -> 가능한 글 목록. 삼항은 갈래마다, + 는 이어 붙이고(값 자리는 {}), ||·&& 는 조각마다."""
    e = expr.strip()
    while e.startswith('(') and e.endswith(')') and not top_positions(e[1:-1] + ')', [')']) :
        e = e[1:-1].strip()
    m = STR_RE.fullmatch(e)
    if m:
        return [] if (m.group(1) == '`' and '${' in m.group(2)) else [m.group(2)]
    qs = [p for p in top_positions(e, ['??', '?.', '?']) if p[1] == '?']
    if qs:
        q = qs[0][0]
        depth, colon = 0, -1
        for pos, t in top_positions(e[q + 1:], ['?', ':']):
            if t == '?':
                depth += 1
            elif depth == 0:
                colon = q + 1 + pos
                break
            else:
                depth -= 1
        if colon > 0:
            return label_candidates(e[q + 1:colon]) + label_candidates(e[colon + 1:])
    logic = top_positions(e, ['||', '&&', '??'])
    if logic:
        out, last = [], 0
        for pos, t in logic:
            out += label_candidates(e[last:pos])
            last = pos + len(t)
        return out + label_candidates(e[last:])
    parts, last = [], 0
    for pos, t in top_positions(e, ['+']):
        parts.append(e[last:pos])
        last = pos + 1
    parts.append(e[last:])
    if len(parts) > 1:
        out = ''
        for part in parts:
            mm = STR_RE.fullmatch(part.strip())
            out += mm.group(2) if mm and not (mm.group(1) == '`' and '${' in mm.group(2)) else '{}'
        return [out] if HANGUL.search(out) else []
    return []


def button_labels(mask, calls, line_idx):
    """[(line, label)]: h('button') 의 text·글자 자식, Button({text|label})."""
    out = []
    for c in calls:
        is_btn = (c.name == 'h' and c.tag == 'button') or c.name == 'Button'
        if not is_btn:
            continue
        args = split_args(c.args)
        exprs = []
        if c.name == 'h':
            props = args[1][0].strip() if len(args) > 1 else ''
            rest = args[2:]
            if props.startswith('{'):
                for it, off in split_args(props[1:-1] if props.endswith('}') else props[1:]):
                    km = re.match(r"""\s*['"]?(text|label)['"]?\s*:\s*(.*)$""", it, re.S)
                    if km:
                        exprs.append(km.group(2))
            else:
                rest = args[1:]
            if not exprs:
                for it, off in rest:
                    if STR_RE.fullmatch(it.strip()):
                        exprs.append(it)
        else:
            props = args[0][0].strip() if args else ''
            for it, off in split_args(props[1:-1] if props.startswith('{') and props.endswith('}') else props):
                km = re.match(r"""\s*['"]?(text|label)['"]?\s*:\s*(.*)$""", it, re.S)
                if km:
                    exprs.append(km.group(2))
        ln = line_at(line_idx, c.start)
        for ex in exprs:
            for lab in label_candidates(ex):
                if HANGUL.search(lab):
                    out.append((ln, lab))
    return out


def scan_js(rel, src, ui_present):
    base = rel.rsplit('/', 1)[-1]
    is_ui = base == COMPONENT_JS
    out = []
    mask = mask_js_comments(src)
    idx = line_index(src)
    calls = find_calls(mask)

    def L(pos):
        return line_at(idx, pos)

    if not is_ui:
        for m in re.finditer(r"""\bh\(\s*(['"`])button\1|createElement\(\s*['"]button['"]|<button\b""", mask):
            out.append(vio(rel, L(m.start()), 'R-BTN-1', '버튼을 Button 컴포넌트 밖에서 직접 만듦: %s' % mask[m.start():m.start() + 24].split('\n')[0]))
        for m in re.finditer(r"""['"]aria-modal['"]\s*:|setAttribute\(\s*['"]aria-modal|<[^<>'"]*\baria-modal=|\brole['"]?\s*:\s*['"](?:alert)?dialog['"]|setAttribute\(\s*['"]role['"]\s*,\s*['"](?:alert)?dialog|\.showModal\(""", mask):
            out.append(vio(rel, L(m.start()), 'R-DIALOG-1', '대화상자를 Dialog 컴포넌트 밖에서 직접 만듦(aria-modal/role=dialog/showModal)'))
        # R-BTN-1: 변형 이름은 넷(primary·secondary·success·danger)뿐
        for c in calls:
            if c.name != 'Button':
                continue
            for vm in re.finditer(r"""['"]?\bvariant['"]?\s*:\s*""", c.args):
                expr = c.args[vm.end():]
                end = top_positions(expr, [','])
                expr = expr[:end[0][0]] if end else expr
                q = top_positions(expr, ['?'])
                if q:
                    expr = expr[q[0][0] + 1:]  # 삼항이면 조건(r.risk === 'x')이 아니라 값 두 개만 본다
                for sm in STR_RE.finditer(expr):
                    if sm.group(2) not in BUTTON_VARIANTS:
                        out.append(vio(rel, L(c.start), 'R-BTN-1', '버튼 변형 "%s" 은 없음(primary·secondary·success·danger 중 하나)' % sm.group(2)))
        # R-FORM-1: 입력칸 이름
        for c in calls:
            if c.name == 'h' and c.tag in ('input', 'textarea', 'select'):
                if re.search(r"""['"]?type['"]?\s*:\s*['"]hidden['"]""", c.args):
                    continue
                if re.search(r"""aria-label(?:ledby)?['"]?\s*:|['"]?\bid['"]?\s*:|aria-hidden""", c.args):
                    continue
                if any(p == ('h', 'label') for p in c.parents):
                    continue
                out.append(vio(rel, L(c.start), 'R-FORM-1', '입력칸(%s)에 이름이 없음: aria-label 이나 보이는 label 이 필요(placeholder 는 이름이 아님)' % c.tag))
    # R-STATE-1: 선택 class
    for m in re.finditer(r"""classList\.(?:add|toggle|remove|contains)\(\s*(['"])([^'"]+)\1""", mask):
        if m.group(2).strip() in SELECT_CLASS_NAMES:
            out.append(vio(rel, L(m.start()), 'R-STATE-1', '선택 상태를 class(%s)로만 표시. aria-pressed/selected/current/checked 로' % m.group(2)))
    for m in re.finditer(r"""(['"])([^'"\n]*)\1""", mask):
        s = m.group(2)
        pre = mask[max(0, m.start() - 40):m.start()]
        if re.search(r"""(class|className)['"]?\s*:\s*[^,}]*$|\?\s*$|:\s*$""", pre) is None and not re.search(r"""\+\s*$""", pre):
            continue
        if s.strip() in SELECT_CLASS_NAMES and re.search(r"""\?\s*$|(class|className)['"]?\s*:\s*[^,}]*$|\+\s*$|:\s*$""", pre):
            # 삼항(조건 ? 'on' : '')·클래스 문자열 조각만 센다. 비교(=== 'on')·'on' 값 문자열은 앞뒤 문맥으로 가른다
            post = mask[m.end():m.end() + 12]
            if re.search(r"""[=!]=\s*$""", pre) or re.match(r"""\s*[=!]==?""", post):
                continue
            if re.search(r"""\?\s*$""", pre) or re.search(r"""(class|className)['"]?\s*:""", pre) or re.search(r"""\+\s*$""", pre):
                out.append(vio(rel, L(m.start()), 'R-STATE-1', '선택 상태 class "%s" 로 표시. aria-pressed/selected/current/checked 로' % s.strip()))
    for m in re.finditer(r"""(class|className)['"]?\s*:\s*(['"])([^'"\n]*)\2""", mask):
        if any(t in SELECT_CLASS_NAMES for t in m.group(3).split()):
            out.append(vio(rel, L(m.start()), 'R-STATE-1', '선택 상태를 class(%s)로 표시. aria-* 로' % m.group(3)))
    # 색 리터럴(JS)
    rows_all = js_rows(src, rel)
    for m in STR_RE.finditer(mask):
        s = m.group(2)
        if re.search(r'(?:^|[\s:(,;])#[0-9a-fA-F]{3,8}\b', s) or COLOR_FUNC.search(s):
            hm = re.search(r'(?:^|[\s:(,;])(#[0-9a-fA-F]{3,8})\b', s)
            if hm and not re.search(r'[a-fA-F]', hm.group(1)) and len(hm.group(1)) <= 6:
                continue  # #865 같은 이슈 번호
            if s.strip().startswith('#') and re.fullmatch(r'#[0-9a-zA-Z_-]*[g-zG-Z_-][0-9a-zA-Z_-]*', s.strip()):
                continue
            out.append(vio(rel, L(m.start()), 'R-TOKEN-1', 'JS 색 리터럴 "%s". 역할 토큰(var(--c-*))으로' % s.strip()[:40]))
    # 문구
    spans = [(c.open, c.close) for c in calls if c.name in FEEDBACK_COMPONENTS]
    # 화면 제목(h1·h2)의 글은 빈 상태 문구가 아니라 제목이다(R-FEEDBACK-1 에서 뺀다)
    heads = [(c.open, c.close) for c in calls if c.name == 'h' and c.tag in ('h1', 'h2')]
    out += copy_checks(rel, rows_all, is_py=False,
                       in_component=lambda ln, col: any(a < idx[ln - 1] + col - 1 < b for a, b in spans),
                       in_heading=lambda ln, col: any(a < idx[ln - 1] + col - 1 < b for a, b in heads))
    # R-COPY-2: 버튼 글
    if not is_ui or True:
        for ln, lab in button_labels(mask, calls, idx):
            raw = lab.strip()
            core = RE_BTN_NORM.sub('', raw).strip() if raw else raw
            if not core or not HANGUL.search(core):
                continue
            for rx, msg in COPY_BANS_BUTTON + COPY_BANS_ALL:
                if rx.search(raw):
                    out.append(vio(rel, ln, 'R-COPY-2', '버튼 글 금지 동의어: %s ("%s")' % (msg, raw[:30])))
                    break
            else:
                if not core.endswith('기') and not re.search(r'(중|중이에요|하는 중)$', core) and '{}' not in raw[-3:]:
                    out.append(vio(rel, ln, 'R-COPY-2', '버튼 글이 「…하기」 꼴이 아님: "%s"' % raw[:30]))
    # R-BTN-6
    if ui_present:
        pass  # check_icon_buttons 에서 파일을 넘나들어 처리
    return out, calls


def parse_icon_meanings(ui_src):
    """ui.js 의 ICON_MEANINGS 표 -> {아이콘: set(뜻 문자열)}, 못 찾으면 None."""
    m = re.search(r'\bICON_MEANINGS\s*=\s*\{', ui_src)
    if not m:
        return None
    i, d = m.end() - 1, 0
    j = i
    while j < len(ui_src):
        if ui_src[j] == '{':
            d += 1
        elif ui_src[j] == '}':
            d -= 1
            if d == 0:
                break
        j += 1
    body = ui_src[i + 1:j]
    table = {}
    for it, _ in split_args(body):
        km = re.match(r"""\s*['"]?([\w-]+)['"]?\s*:\s*(.*)$""", it, re.S)
        if km:
            table[km.group(1)] = set(s.group(2) for s in STR_RE.finditer(km.group(2)))
    return table


def check_icon_buttons(sources_js, ui_src):
    out = []
    table = parse_icon_meanings(ui_src)
    if table is None:
        return None
    for rel, src in sources_js:
        if rel.rsplit('/', 1)[-1] == COMPONENT_JS:
            continue
        mask = mask_js_comments(src)
        idx = line_index(src)
        for c in find_calls(mask):
            if c.name != 'IconButton':
                continue
            ic = re.search(r"""\bicon['"]?\s*:\s*(['"])([^'"]+)\1""", c.args)
            lb = re.search(r"""\b(?:label|ariaLabel|aria-label)['"]?\s*:\s*(['"])([^'"]+)\1""", c.args)
            ln = line_at(idx, c.start)
            if not ic or not lb:
                continue
            if ic.group(2) not in table:
                out.append(vio(rel, ln, 'R-BTN-6', '아이콘 "%s" 가 ICON_MEANINGS 표에 없음' % ic.group(2)))
            elif lb.group(2) not in table[ic.group(2)]:
                out.append(vio(rel, ln, 'R-BTN-6', '아이콘 "%s" 와 라벨 "%s" 의 짝이 ICON_MEANINGS 표에 없음' % (ic.group(2), lb.group(2))))
    return out


# ================================================================ 규칙 번호 동기화
def md_rules(md_text):
    """UI_RULES.md -> {R-id: set('정적','실측','사람')}"""
    res = {}
    for m in re.finditer(r'^### (R-[A-Z0-9]+-\d+)[^\n]*\n(.*?)(?=^#{1,3} |\Z)', md_text, re.S | re.M):
        kinds = set()
        for ln in m.group(2).split('\n'):
            if ln.startswith('검사:'):
                for k in ('정적', '실측', '사람'):
                    if k in ln:
                        kinds.add(k)
        res[m.group(1)] = kinds
    return res


def check_rule_sync(md_text, render_ids, static_ids=None, human_ids=None, md_rel='plugins/harness/console/UI_RULES.md'):
    static_ids = set(static_ids if static_ids is not None else STATIC_RULES) | META_RULES
    human_ids = set(human_ids if human_ids is not None else HUMAN_RULES)
    render_ids = set(render_ids)
    rules = md_rules(md_text)
    out = []
    lines = md_text.split('\n')
    for rid, kinds in rules.items():
        if rid in static_ids or rid in render_ids or rid in human_ids:
            continue
        ln = next((i for i, l in enumerate(lines, 1) if l.startswith('### ' + rid)), 1)
        out.append(vio(md_rel, ln, 'R-META-2', '%s 가 검사 스크립트(정적)에도 실측 목록에도 없음(문서 표시: %s)' % (rid, '·'.join(sorted(kinds)) or '검사 줄 없음')))
    for rid in sorted(static_ids - META_RULES):
        if rid not in rules:
            out.append(vio('scripts/check_console_ui.py', 1, 'R-META-2', '%s 가 UI_RULES.md 에 없음(스크립트에만 있는 규칙)' % rid))
    return out


def load_render_rules(root):
    d = os.path.join(root, 'checker/tests/console_ui')
    ids = set()
    found = False
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if not fn.endswith('.py'):
                continue
            try:
                src = open(os.path.join(d, fn), encoding='utf-8').read()
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                is_rules = (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'RULES' for t in node.targets)) or \
                    (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == 'RULES')
                if is_rules:
                    seg = ast.get_source_segment(src, node) or ''
                    ids.update(re.findall(r'R-[A-Z0-9]+-\d+', seg))
                    found = True
    return (ids if found else set(RENDER_RULES)), found


# ================================================================ 한데 묶기
def check_sources(sources, strict_layout=False, md_text=None, render_ids=None):
    """sources: {상대경로: 본문}. 반환 dict(violations, warnings, allows, not_checked, notes)."""
    raw = []
    not_checked = collections.OrderedDict()
    notes = []
    css_list = [(r, t) for r, t in sorted(sources.items()) if r.endswith('.css')]
    js_list = [(r, t) for r, t in sorted(sources.items()) if r.endswith('.js')]
    html_list = [(r, t) for r, t in sorted(sources.items()) if r.endswith('.html')]
    py_list = [(r, t) for r, t in sorted(sources.items()) if r.endswith('.py')]
    ui_src = next((t for r, t in js_list if r.rsplit('/', 1)[-1] == COMPONENT_JS), None)
    has_ui_css = any(r.rsplit('/', 1)[-1] == COMPONENT_CSS for r, _ in css_list)
    for rel, text in css_list:
        raw += scan_css(rel, text, strict_layout)
    raw += css_scoped_checks(css_list)
    for rel, src in js_list:
        v, _ = scan_js(rel, src, ui_src is not None)
        raw += v
    for rel, src in html_list:
        raw += copy_checks(rel, html_rows(src, rel), is_py=False)
    for rel, src in py_list:
        try:
            raw += copy_checks(rel, py_rows(src, rel), is_py=True)
        except SyntaxError as e:
            not_checked['파일:' + rel] = '파이썬 문법 오류로 문구를 못 읽음(%s)' % e
    for rel, src in sorted(sources.items()):
        if rel == WORKFLOW_JSON:
            raw += workflow_term_checks(rel, src, not_checked)
    # R-BTN-6
    if ui_src is None:
        not_checked['R-BTN-6'] = 'static/ui.js 가 없어 ICON_MEANINGS 표와 IconButton 짝을 대조하지 못함'
    else:
        r = check_icon_buttons(js_list, ui_src)
        if r is None:
            not_checked['R-BTN-6'] = 'ui.js 에 ICON_MEANINGS 표가 없어 짝을 대조하지 못함'
        else:
            raw += r
    # R-BTN-2 상태 규칙 유무
    if not has_ui_css:
        not_checked['R-BTN-2(상태 규칙 유무)'] = 'static/ui.css 가 없어 버튼의 hover·active·focus-visible·disabled 규칙 유무를 보지 못함(opacity 금지는 검사함)'
    else:
        ui_rel, ui_text = next((r, t) for r, t in css_list if r.rsplit('/', 1)[-1] == COMPONENT_CSS)
        rules, _ = parse_css(ui_text)
        btn_sels = [r.selector for r in rules if re.search(r'btn|button', r.selector)]
        if not btn_sels:
            raw.append(vio(ui_rel, 1, 'R-BTN-2', 'ui.css 에 버튼 규칙(.btn/button)이 없음'))
        else:
            joined = ' '.join(btn_sels)
            for label, rx in (('hover', r':hover'), ('active(누름)', r':active'), ('focus-visible', r':focus-visible'), ('disabled', r':disabled|\[disabled\]|\[aria-disabled|\.(is-)?disabled')):
                if not re.search(rx, joined):
                    raw.append(vio(ui_rel, 1, 'R-BTN-2', 'ui.css 버튼 규칙에 %s 상태가 없음' % label))
    # R-META-2
    if md_text is not None:
        raw += check_rule_sync(md_text, render_ids if render_ids is not None else RENDER_RULES)
    # 예외 적용
    allow_by_file = {}
    allows_out = []
    meta = []
    for rel, text in sorted(sources.items()):
        al = find_allows(text)
        allow_by_file[rel] = al
        for ln, rid, reason in al:
            if not reason:
                meta.append(vio(rel, ln, 'R-META-1', 'ui-allow %s 에 이유가 없음' % rid))
    used = collections.Counter()
    kept = []
    for v in raw:
        hit = None
        for ln, rid, reason in allow_by_file.get(v.file, []):
            if rid == v.rule and reason and ln in (v.line, v.line - 1):
                hit = (ln, rid, reason)
                break
        if hit:
            used[(v.file, hit[0], hit[1])] += 1
        else:
            kept.append(v)
    for rel, al in sorted(allow_by_file.items()):
        for ln, rid, reason in al:
            allows_out.append({'file': rel, 'line': ln, 'rule': rid, 'reason': reason, 'applied': used.get((rel, ln, rid), 0)})
    kept += meta
    # 중복 제거 후 정렬
    seen, final = set(), []
    for v in sorted(kept, key=lambda v: (v.file, v.line, v.rule, v.msg)):
        if v not in seen:
            seen.add(v)
            final.append(v)
    viol = [v for v in final if v.level == 'error']
    warns = [v for v in final if v.level != 'error']
    return {'violations': viol, 'warnings': warns, 'allows': allows_out, 'not_checked': not_checked, 'notes': notes}


def collect_sources(root, errors, notes):
    srcs = {}

    def read(rel):
        try:
            srcs[rel] = open(os.path.join(root, rel), encoding='utf-8').read()
        except (OSError, UnicodeDecodeError) as e:
            errors.append('%s 를 읽지 못함: %s' % (rel, e))
    sdir = os.path.join(root, STATIC)
    if not os.path.isdir(sdir):
        errors.append('%s 폴더가 없음' % STATIC)
        return srcs
    for name in CSS_TARGETS:
        rel = STATIC + '/' + name
        if os.path.exists(os.path.join(root, rel)):
            read(rel)
        else:
            notes.append('%s 없음(건너뜀)' % rel)
    for fn in sorted(os.listdir(sdir)):
        rel = STATIC + '/' + fn
        if fn.endswith('.js') and os.path.isfile(os.path.join(root, rel)):
            if not rel.startswith(JS_SKIP_PREFIX):
                read(rel)
    if os.path.exists(os.path.join(sdir, 'index.html')):
        read(STATIC + '/index.html')
    read(WORKFLOW_JSON) if os.path.exists(os.path.join(root, WORKFLOW_JSON)) else notes.append('%s 없음(건너뜀)' % WORKFLOW_JSON)
    cdir = os.path.join(root, CONSOLE)
    for fn in sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []:
        if fn.endswith('.py'):
            read(CONSOLE + '/' + fn)
    return srcs


def run(root, rules=None, files=None, strict_layout=False):
    errors, notes = [], []
    srcs = collect_sources(root, errors, notes)
    md_path = os.path.join(root, CONSOLE, 'UI_RULES.md')
    md_text = None
    render_ids, found = load_render_rules(root)
    if not found:
        notes.append('checker/tests/console_ui/ 에 RULES 상수가 없어 스크립트 안 RENDER_RULES 를 씀')
    try:
        md_text = open(md_path, encoding='utf-8').read()
    except OSError as e:
        errors.append('UI_RULES.md 를 읽지 못함: %s' % e)
    res = check_sources(srcs, strict_layout=strict_layout, md_text=md_text, render_ids=render_ids)
    res['notes'] = notes + res['notes']
    res['notes'].append('R-FORM-1: 정적으로는 입력칸 이름(aria-label·label)과 placeholder 색만 봄. 규격(높이·여백)은 실측')
    res['errors'] = errors
    res['skipped_css'] = CSS_EXCLUDED

    def keep(v):
        if rules and v.rule not in rules:
            return False
        if files and not any(fnmatch.fnmatch(v.file, f) or f in v.file for f in files):
            return False
        return True
    res['violations'] = [v for v in res['violations'] if keep(v)]
    res['warnings'] = [v for v in res['warnings'] if keep(v)]
    if rules:
        res['allows'] = [a for a in res['allows'] if a['rule'] in rules]
        res['not_checked'] = collections.OrderedDict((k, v) for k, v in res['not_checked'].items() if any(k.startswith(r) for r in rules))
    if files:
        res['allows'] = [a for a in res['allows'] if any(fnmatch.fnmatch(a['file'], f) or f in a['file'] for f in files)]
    return res


def exit_code(res):
    if res['errors']:
        return 2
    if res['violations']:
        return 1
    if res['not_checked']:
        return 2
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='웹 콘솔 UI 규칙 정적 검사(UI_RULES.md)')
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--json', action='store_true', help='JSON 으로 출력')
    ap.add_argument('--summary', action='store_true', help='규칙별 개수만 출력')
    ap.add_argument('--rule', action='append', help='이 규칙만(여러 번 가능). 예: --rule R-COPY-1')
    ap.add_argument('--files', action='append', help='이 파일만(부분 문자열 또는 glob, 여러 번 가능)')
    ap.add_argument('--strict-layout', action='store_true', help='R-LAYOUT-1 을 경고가 아니라 실패로 센다')
    a = ap.parse_args(argv)
    res = run(a.root, set(a.rule) if a.rule else None, a.files, a.strict_layout)
    code = exit_code(res)
    cnt = collections.Counter(v.rule for v in res['violations'])
    wcnt = collections.Counter(v.rule for v in res['warnings'])
    if a.json:
        print(json.dumps({
            'violations': [v._asdict() for v in res['violations']],
            'warnings': [v._asdict() for v in res['warnings']],
            'summary': dict(sorted(cnt.items())), 'warning_summary': dict(sorted(wcnt.items())),
            'allows': res['allows'], 'not_checked': res['not_checked'], 'notes': res['notes'],
            'errors': res['errors'], 'skipped_css': res['skipped_css'], 'exit': code,
        }, ensure_ascii=False, indent=2))
        return code
    if not a.summary:
        for v in res['violations']:
            print('%s:%d %s %s' % (v.file, v.line, v.rule, v.msg))
        for v in res['warnings']:
            print('%s:%d %s [경고] %s' % (v.file, v.line, v.rule, v.msg))
    print('\n== 규칙별 위반 개수 ==')
    for rid in ALL_RULES:
        if a.rule and rid not in a.rule:
            continue
        w = wcnt.get(rid, 0)
        print('%-11s %5d%s' % (rid, cnt.get(rid, 0), ('  (경고 %d)' % w) if w else ''))
    print('위반 합계 %d건, 경고 %d건' % (sum(cnt.values()), sum(wcnt.values())))
    if res['not_checked']:
        print('\n== 검사 못 함(통과 아님) ==')
        for k, v in res['not_checked'].items():
            print('  %s: %s' % (k, v))
    print('\n== 예외(ui-allow) %d건 ==' % len(res['allows']))
    for al in res['allows']:
        print('  %s:%d %s %s (적용 %d건)' % (al['file'], al['line'], al['rule'], al['reason'] or '(이유 없음)', al['applied']))
    for n in res['notes']:
        print('참고: ' + n)
    for e in res['errors']:
        print('오류: ' + e, file=sys.stderr)
    print('규칙 적용 범위 밖 CSS: ' + ', '.join('%s(%s)' % (k, v) for k, v in sorted(res['skipped_css'].items())))
    return code


if __name__ == '__main__':
    sys.exit(main())
