"""웹 콘솔 UI 규칙 실측 검사(UI_RULES.md 의 '실측' 규칙).

  python -m checker.tests.console_ui.check [--themes post-light,post-dark,sauce] [--widths 1440,1024,768] [--screens G-10,X-plan]
                                           [--rule R-BTN-3] [--shots DIR] [--json OUT] [--ports 4896,4897,4898,4899]

시험 콘솔(checker/tests/console_mockup)을 띄워 화면 × 테마 × 폭을 헤드리스 브라우저로 열고 measure.js 로 재서 rules.py 로 판정한다.
화면·테마 단위로 작업자 프로세스를 나눠(포트마다 서버·브라우저 하나) 병렬로 돈다. 사용자 콘솔(4873)은 건드리지 않는다.
출력(탭으로 구분): 테마 폭 화면 R-ID 선택자 값 설명.  종료 코드: 0 위반 없음, 1 위반 있음, 2 검사 못 함(브라우저 없음 등, 통과로 치지 않는다).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
JS = (HERE / "measure.js").read_text(encoding="utf-8")
NO_ANIM = "(function(){var s=document.createElement('style');s.textContent='*,*::before,*::after{transition:none!important;animation:none!important;scroll-behavior:auto!important}';document.head.appendChild(s)})()"
DEFAULT_THEMES = "post-light,post-dark,sauce"
DEFAULT_WIDTHS = "1440,1024,768"
DEFAULT_PORTS = "4896,4897,4898,4899"
TAB_CAP = 120


def _split(s: str) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()]


def load_icon_paths(repo: Path = REPO) -> dict[str, str]:
    """static/*.js 의 아이콘 표(`이름: { d: '...' }`)에서 path d -> 이름."""
    out: dict[str, str] = {}
    for p in sorted((repo / "plugins" / "harness" / "console" / "static").glob("*.js")):
        for m in re.finditer(r"([A-Za-z]+):\s*\{\s*d:\s*'([^']*)'", p.read_text(encoding="utf-8", errors="replace")):
            out.setdefault(m.group(2), m.group(1))
    return out


# ---------------------------------------------------------------- 작업자(브라우저 하나)
def _tab_walk(br) -> list[dict]:
    br.call("Emulation.setFocusEmulationEnabled", enabled=True)
    br.evaluate("(function(){if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();window.__uiPrev=null;window.scrollTo(0,0);document.querySelectorAll('[data-uitab]').forEach(function(e){e.removeAttribute('data-uitab')});try{getSelection().setBaseAndExtent(document.body,0,document.body,0)}catch(e){}})()")
    steps: list[dict] = []
    for k in range(TAB_CAP):
        br.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)
        br.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9, nativeVirtualKeyCode=9)
        time.sleep(0.03)
        o = br.evaluate("window.__uiTab()")
        if steps and o.get("prevBlur") is not None:
            steps[-1]["blur"] = o["prevBlur"]
        cur = o.get("cur")
        if not cur or cur.get("seen"):
            break
        steps.append(cur)
    return steps


def _press(br, key, code, vk, text=None, shift=False):
    p = dict(key=key, code=code, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk, modifiers=8 if shift else 0)
    if text:
        p["text"] = text
    br.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **p)
    br.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
    time.sleep(0.25)


_DLG_STATE = """(function(){var a=document.activeElement;var d=document.querySelector('.nb-dialog,.modal,[role=dialog],dialog[open]');
function desc(e){return !e?'':e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\\s+/).slice(0,2).join('.'):'')}
var visible=!!(d&&d.getClientRects().length&&!d.hidden);
var main=document.querySelector('main')||document.getElementById('app');var inert=!!(main&&(main.closest('[inert]')||main.hasAttribute('inert')));
var hdr=document.querySelector('header');var inert2=!!(hdr&&hdr.closest('[inert]'));
var close=!!(d&&Array.prototype.some.call(d.querySelectorAll('button'),function(b){var t=(b.getAttribute('aria-label')||b.title||b.innerText||'');return /닫기|✕|×|close/i.test(t)}));
return {visible:visible,sel:desc(d),active:desc(a),inDialog:!!(d&&a&&d.contains(a)),onTitle:!!(d&&a&&d.contains(a)&&/^H[1-3]$/.test(a.tagName)),hasH2:!!(d&&d.querySelector('h2')),inert:inert&&inert2,hasClose:close}})()"""


def _probe_dialog(br, base_url, path, cfg, opener) -> dict:
    from checker.tests.console_ui import screens as S
    br.goto(base_url + path)
    S.settle(br, {k: v for k, v in cfg.items() if k not in ("clicks", "ready")})
    br.call("Emulation.setFocusEmulationEnabled", enabled=True)
    ok = br.evaluate(f"(function(){{var e=document.querySelector({json.dumps(opener)});if(!e)return false;e.focus();return document.activeElement===e}})()")
    out: dict = {"opener": opener}
    if not ok:
        out["unmeasured"] = "열 단추를 못 찾거나 포커스를 못 줌"
        return out
    _press(br, "Enter", "Enter", 13, "\r")
    time.sleep(0.4)
    st = br.evaluate(_DLG_STATE)
    out.update(sel=st["sel"], active=st["active"], opened=st["visible"], focusOnTitle=st["onTitle"] if st["visible"] else None, hasH2=st["hasH2"] if st["visible"] else None,
               hasClose=st["hasClose"] if st["visible"] else None, inertBehind=st["inert"] if st["visible"] else None)
    if not st["visible"]:
        return out
    for _ in range(12):
        _press(br, "Tab", "Tab", 9)
    out["tabTrapped"] = br.evaluate(_DLG_STATE)["inDialog"]
    _press(br, "Escape", "Escape", 27)
    after = br.evaluate(_DLG_STATE)
    out["escCloses"] = not after["visible"]
    if not after["visible"]:
        out["focusReturns"] = br.evaluate(f"document.activeElement===document.querySelector({json.dumps(opener)})")
    return out


def run_worker(args) -> int:
    from checker.tests.console_mockup.cdp import Browser, find_browser
    from checker.tests.console_mockup.fake_console import lib
    from checker.tests.console_ui import screens as S
    exe = find_browser()
    if not exe:
        Path(args.out).write_text(json.dumps({"fatal": "브라우저를 못 찾음"}), encoding="utf-8")
        return 2
    themes, widths = _split(args.themes), [int(x) for x in _split(args.widths)]
    res: dict = {}
    unm: dict = {}
    if getattr(args, "resume", False) and Path(args.out).exists():  # 도중에 죽었던 작업자가 이어서: 이미 잰 것은 건너뛴다
        try:
            prev = json.loads(Path(args.out).read_text(encoding="utf-8"))
            res, unm = prev.get("measures", {}), {}
        except Exception:  # noqa: BLE001
            pass
    shots = Path(args.shots) if args.shots else None
    try:
        with Browser(exe) as br:
            for sid in _split(args.screens):
                ent = S.SCREENS[sid]
                cfg, opt = ent["cfg"], ent["opt"]
                ths = [t for t in themes if not (opt.get("only_post") and t == "sauce")]
                path = None
                if all(f"{sid}|{t}|{w}" in res for t in ths for w in widths):
                    continue
                try:
                    if not opt.get("kill_server"):
                        lib.start_server(first_run_done=not cfg.get("first_run"))
                        api = lib.Api().login()
                        path = ent["build"](api)
                        br.set_cookie("harness_console", api.cookie, lib.BASE)
                except Exception as e:  # noqa: BLE001
                    for t in ths:
                        for w in widths:
                            unm[f"{sid}|{t}|{w}"] = f"상태 만들기 실패 {type(e).__name__}: {str(e)[:160]}"
                    print(f"{sid} 상태 만들기 실패 {e}", flush=True)
                    continue
                for t in ths:
                    for w in widths:
                        key = f"{sid}|{t}|{w}"
                        if key in res:
                            continue
                        try:
                            if opt.get("kill_server"):
                                lib.start_server(first_run_done=True)
                                api = lib.Api().login()
                                path = ent["build"](api)
                                br.set_cookie("harness_console", api.cookie, lib.BASE)
                            if opt.get("bad_cookie"):
                                br.set_cookie("harness_console", "bad-cookie-value", lib.BASE)
                            br.set_viewport(w, 1000)
                            th, mode = S.apply_theme(br, t, opt.get("fx", "1"))
                            if cfg.get("first_run"):
                                (lib.STATE / "first-run.json").unlink(missing_ok=True)
                                (lib.STATE / "folder-intro.json").unlink(missing_ok=True)
                            br.goto(lib.BASE + path)
                            S.settle(br, cfg)
                            if opt.get("kill_server"):
                                lib.stop_server()
                                time.sleep(8)
                            br.evaluate(NO_ANIM)
                            got = br.evaluate(JS)
                            if got["meta"]["theme"] != th or (th == "post" and got["meta"]["mode"] != mode):
                                unm[key] = f"테마가 안 걸림(data-theme={got['meta']['theme']!r} data-mode={got['meta']['mode']!r})"
                                continue
                            if w == 1440 and t != "sauce":
                                got["tab"] = _tab_walk(br)
                            if shots:
                                d = shots / t
                                d.mkdir(parents=True, exist_ok=True)
                                br.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")  # Tab 검사가 남긴 포커스(건너뛰기 링크 등)가 캡처에 찍히지 않게
                                br.screenshot(d / f"{sid}-{w}.png")
                            if w == 1440 and t != "sauce" and opt.get("dialog"):
                                got["dialog"] = _probe_dialog(br, lib.BASE, path, cfg, opt["dialog"])
                            res[key] = got
                            print(f"ok {key}", flush=True)
                            if len(res) % 6 == 0:  # 도중에 죽어도 지금까지 잰 것은 남게 가끔 쓴다
                                Path(args.out).write_text(json.dumps({"measures": res, "unmeasured": unm}, ensure_ascii=False), encoding="utf-8")
                        except Exception as e:  # noqa: BLE001
                            unm[key] = f"{type(e).__name__}: {str(e)[:200]}"
                            print(f"측정 못 함 {key}: {unm[key]}", flush=True)
    finally:
        try:
            lib.stop_server()
        except Exception as e:  # noqa: BLE001
            print("서버 정리 실패", e, flush=True)
        Path(args.out).write_text(json.dumps({"measures": res, "unmeasured": unm}, ensure_ascii=False), encoding="utf-8")
    return 0


# ---------------------------------------------------------------- 판정(순수 함수: 시험하기 쉽게 따로 둔다)
BASELINE_FILE = HERE / "sauce_baseline.json"


def load_baseline(path: Path = BASELINE_FILE) -> Counter:
    """sauce_baseline.json -> Counter{(화면, 폭, 규칙, 요소 키): 개수}. 파일이 없으면 빈 Counter(Sauce 위반이 전부 새 것으로 센다)."""
    if not Path(path).exists():
        return Counter()
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return Counter({(e["screen"], e["width"], e["rule"], e["key"]): e["n"] for e in d.get("entries", [])})


def baseline_entries(hits) -> list[dict]:
    """Sauce 위반(기준선 규칙)을 (화면, 폭, 규칙, 요소 키)별 개수로 묶는다. 기준선 파일의 entries."""
    from checker.tests.console_ui import rules
    c: Counter = Counter()
    for h in hits:
        if h.theme == "sauce" and h.rule in rules.BASELINE_RULES:
            c[(h.screen, h.width, h.rule, rules.elem_key(h.rule, h.sel, h.value, h.desc))] += 1
    return [{"screen": k[0], "width": k[1], "rule": k[2], "key": k[3], "n": n} for k, n in sorted(c.items())]


def judge(measures: dict, rule_filter: str | None = None, allow_table: dict | None = None, baseline: Counter | None = None, baselined: list | None = None):
    """measures: {"화면|테마|폭": 측정값}. -> (hits, allowed). hits 는 allow 로 빠진 것을 뺀 위반 목록.

    Sauce 는 '기준선보다 늘지 않음'(R-SAUCE-1): baseline(없으면 sauce_baseline.json)에 있는 (화면, 폭, 규칙, 요소 키)는 그 개수까지 hits 에서 빼
    baselined 목록(주면)에 담는다. baseline={} 로 부르면 Sauce 위반이 전부 hits 에 남는다(기준선을 새로 뽑을 때)."""
    from checker.tests.console_ui import allow, rules
    from checker.tests.console_ui.screens import RULE_THEMES
    hits: list = []
    allowed: list = []
    seen = set()
    left = Counter(load_baseline() if baseline is None else baseline)
    pending: list = []  # 기준선 규칙의 Sauce 위반

    def add(h):
        if rule_filter and h.rule != rule_filter:
            return
        k = (h.theme, h.width, h.screen, h.rule, h.sel, h.value)
        if k in seen:
            return
        seen.add(k)
        why = allow.is_allowed(h.rule, h.screen, h.sel, allow_table)
        if not why and h.theme == "sauce" and h.rule in rules.BASELINE_RULES:
            pending.append(h)  # 기준선과 견주는 것은 모든 위반을 모은 뒤 한꺼번에(아래)
            return
        (allowed if why else hits).append((h, why) if why else h)

    items = []
    for key, m in sorted(measures.items()):
        screen, theme, w = key.split("|")
        w = int(w)
        items.append((theme, w, screen, m))
        for rid, fns in rules.ONE.items():
            if theme == "sauce" and rid not in rules.SAUCE_RULES:
                continue
            if rid not in rules.EVERY_WIDTH and w != 1440:
                continue
            for fn in fns:
                for v in fn(m):
                    add(rules.Hit(theme, w, screen, v.rule, v.sel, v.value, v.desc))
    base = [(t, w, s, m) for t, w, s, m in items if w == 1440 and t in RULE_THEMES]
    for rid, fns in rules.ALL.items():
        for fn in fns:
            for h in fn(base):
                add(h)
    # Sauce 기준선: 1단계 (화면, 폭, 규칙, 태그|종류|글)이 같은 것을, 2단계 글만 다른 것(문구가 바뀌어도 같은 요소)을 기준선 개수까지 뺀다.
    def exact(h):
        return (h.screen, h.width, h.rule, rules.elem_key(h.rule, h.sel, h.value, h.desc))

    rest = []
    for h in pending:
        k = exact(h)
        if left[k] > 0:
            left[k] -= 1
            if baselined is not None:
                baselined.append(h)
        else:
            rest.append(h)
    loose: Counter = Counter()
    for k, n in left.items():
        if n > 0:
            loose[k[:3] + ("|".join(k[3].split("|")[:2]),)] += n
    for h in rest:
        k = exact(h)
        lk = k[:3] + ("|".join(k[3].split("|")[:2]),)
        if loose[lk] > 0:
            loose[lk] -= 1
            if baselined is not None:
                baselined.append(h)
        else:
            hits.append(h)
    return hits, allowed


def summarize(hits, measures, unmeasured) -> str:
    from checker.tests.console_ui import rules
    out = []
    by_rule = Counter(h.rule for h in hits)
    out.append("== 규칙별 위반 (위반 줄 수 / 설명) ==")
    for rid in sorted(rules.RULES):
        out.append(f"{rid:11} {by_rule.get(rid, 0):5}  {rules.RULES[rid]}")
    out.append("== 테마별 위반 ==")
    bt = Counter(h.theme for h in hits)
    for t in sorted(bt):
        out.append(f"{t:11} {bt[t]:5}")
    out.append("== 규칙 x 테마 ==")
    rt = defaultdict(Counter)
    for h in hits:
        rt[h.rule][h.theme] += 1
    for rid in sorted(rt):
        out.append(f"{rid:11} " + "  ".join(f"{t}={rt[rid][t]}" for t in sorted(rt[rid])))
    out.append("== 화면별 위반(상위) ==")
    bs = Counter(h.screen for h in hits)
    for s, n in bs.most_common(60):
        out.append(f"{s:20} {n:5}")
    out.append(f"== 측정한 화면x테마x폭 {len(measures)}건, 측정 못 함 {len(unmeasured)}건 ==")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m checker.tests.console_ui.check")
    ap.add_argument("--themes", default=DEFAULT_THEMES)
    ap.add_argument("--widths", default=DEFAULT_WIDTHS)
    ap.add_argument("--screens", default="")
    ap.add_argument("--rule", default="")
    ap.add_argument("--shots", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--ports", default=DEFAULT_PORTS)
    ap.add_argument("--raw", default="", help="측정 원자료를 이 폴더에 쓴다(판정만 다시 돌릴 때 --from-raw)")
    ap.add_argument("--from-raw", default="", help="이 폴더의 원자료로 판정만 다시 돈다(브라우저 안 씀)")
    ap.add_argument("--write-sauce-baseline", default="", help="이 코드의 Sauce 측정값으로 기준선 파일을 쓴다(작업 전 코드에서 돌릴 것)")
    ap.add_argument("--resume", action="store_true", help="--raw 폴더에 있던 작업자 결과를 이어서(죽은 실행을 마저 돈다)")
    ap.add_argument("--worker", action="store_true")
    ap.add_argument("--port", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)

    if a.worker:
        os.environ["CONSOLE_CHECK_PORT"] = a.port
        os.environ["CONSOLE_CHECK_REPO"] = str(REPO)
        os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
        sys.path.insert(0, str(REPO))
        return run_worker(a)

    sys.path.insert(0, str(REPO))
    from checker.tests.console_ui import allow, rules, screens as S
    bad = allow.validate()
    if bad:
        print("allow.py 오류: " + "; ".join(bad))
        return 2
    rules.ICON_PATHS.update(load_icon_paths())
    themes = _split(a.themes)
    for t in themes:
        if t not in S.THEMES:
            print(f"알 수 없는 테마 {t}")
            return 2
    want = _split(a.screens)
    todo = [s for s in S.SCREENS if not want or any(s == w or (w.endswith("*") and s.startswith(w[:-1])) for w in want)]
    if not todo:
        print("고른 화면이 없음")
        return 2
    t0 = time.time()
    measures: dict = {}
    unmeasured: dict = {}
    if a.from_raw:
        for p in sorted(Path(a.from_raw).glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            measures.update(d.get("measures", {}))
            unmeasured.update(d.get("unmeasured", {}))
        for k in [k for k in unmeasured if k in measures]:  # 나중에 다시 재서 잰 것은 '측정 못 함' 에서 뺀다(여러 번 나눠 돈 원자료를 합칠 때)
            del unmeasured[k]
    else:
        from checker.tests.console_mockup.cdp import find_browser
        if not find_browser():
            print("검사 못 함: 헤드리스 브라우저(Chrome·Edge·Chromium)를 못 찾았어요. 통과로 치지 않아요.")
            return 2
        ports = _split(a.ports)
        n = max(1, min(len(ports), len(todo)))
        shards = [todo[i::n] for i in range(n)]
        tmp = Path(a.raw) if a.raw else Path(os.environ.get("TMPDIR", "/tmp")) / f"console-ui-{os.getpid()}"
        tmp.mkdir(parents=True, exist_ok=True)
        procs = []
        for i, sh in enumerate(shards):
            out = tmp / f"worker{i}.json"
            if not a.resume:
                out.unlink(missing_ok=True)
            cmd = [sys.executable, "-m", "checker.tests.console_ui.check", "--worker", "--port", ports[i], "--screens", ",".join(sh), "--themes", a.themes, "--widths", a.widths, "--out", str(out)]
            if a.shots:
                cmd += ["--shots", a.shots]
            if a.resume:
                cmd += ["--resume"]
            log = open(tmp / f"worker{i}.log", "w", encoding="utf-8")
            procs.append((subprocess.Popen(cmd, cwd=str(REPO), stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1")), out, tmp / f"worker{i}.log"))
        last = 0.0
        while any(p.poll() is None for p, _, _ in procs):
            time.sleep(2)
            if time.time() - last > 60:
                last = time.time()
                done = sum(Path(lg).read_text(encoding="utf-8", errors="replace").count("\nok ") + (1 if Path(lg).read_text(encoding="utf-8", errors="replace").startswith("ok ") else 0) for _, _, lg in procs)
                print(f"[{int(time.time() - t0)}초] 측정 {done}건 끝", file=sys.stderr, flush=True)
        for p, out, lg in procs:
            if not out.exists():
                unmeasured[f"worker|{out.name}"] = "작업자가 결과 없이 끝남: " + Path(lg).read_text(encoding="utf-8", errors="replace")[-300:]
                continue
            d = json.loads(out.read_text(encoding="utf-8"))
            if d.get("fatal"):
                print("검사 못 함: " + d["fatal"])
                return 2
            measures.update(d["measures"])
            unmeasured.update(d["unmeasured"])
    if not measures:
        print("검사 못 함: 측정한 화면이 하나도 없어요. 통과로 치지 않아요.")
        for k, v in sorted(unmeasured.items())[:20]:
            print("  측정 못 함", k, v)
        return 2

    if a.write_sauce_baseline:
        raw_hits, _ = judge(measures, None, None, baseline=Counter())
        ents = baseline_entries(raw_hits)
        by_rule = Counter()
        for e in ents:
            by_rule[e["rule"]] += e["n"]
        Path(a.write_sauce_baseline).write_text(json.dumps({
            "note": "Sauce 기준선(R-SAUCE-1 '기준선보다 늘지 않음'): 작업 전 코드의 Sauce 위반. 키 = 화면·폭·규칙·요소(태그|종류|글). 이 목록에 없는 Sauce 위반이 생기면 실측이 실패한다.",
            "commit": os.environ.get("BASELINE_COMMIT", ""), "counts": dict(sorted(by_rule.items())), "total": sum(by_rule.values()),
            "unmeasured": sorted(k for k in unmeasured if "|sauce|" in k), "entries": ents}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"기준선 {sum(by_rule.values())}건 ({', '.join(f'{r} {n}' for r, n in sorted(by_rule.items()))}) -> {a.write_sauce_baseline}")
        return 0
    baselined: list = []
    hits, allowed = judge(measures, a.rule or None, baselined=baselined)
    for h in sorted(hits, key=lambda h: (h.theme, h.rule, h.screen, h.width, h.sel)):
        print("\t".join([h.theme, str(h.width), h.screen, h.rule, h.sel, h.value, h.desc]))
    print()
    print(summarize(hits, measures, unmeasured))
    if baselined:
        bc = Counter(h.rule for h in baselined)
        print(f"== Sauce 기준선 안이라 뺀 것 {len(baselined)}건 ({', '.join(f'{r} {n}' for r, n in sorted(bc.items()))}) ==")
    if allowed:
        print(f"== 예외로 뺀 것 {len(allowed)}건 ==")
        for h, why in allowed:
            print(f"{h.theme} {h.width} {h.screen} {h.rule} {h.sel} : {why}")
    if unmeasured:
        print("== 검사 못 한 화면 ==")
        for k, v in sorted(unmeasured.items()):
            print(f"측정 못 함 {k}: {v}")
    print("== 시험 콘솔로 못 만드는 화면(검사 못 함) ==")
    for k, v in S.UNMAKEABLE.items():
        print(f"- {k}: {v}")
    print(f"걸린 시간 {int(time.time() - t0)}초")
    if a.json:
        Path(a.json).write_text(json.dumps({"hits": [h._asdict() for h in hits], "baselined": [h._asdict() for h in baselined], "allowed": [{**h._asdict(), "why": w} for h, w in allowed], "unmeasured": unmeasured,
                                            "unmakeable": S.UNMAKEABLE, "measured": sorted(measures), "seconds": int(time.time() - t0)}, ensure_ascii=False, indent=1), encoding="utf-8")
    if hits:
        return 1
    return 2 if unmeasured else 0


if __name__ == "__main__":
    sys.exit(main())
