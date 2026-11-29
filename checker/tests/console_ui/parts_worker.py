"""화면 수집기 한 판. 별도 프로세스로 띄워 데모 콘솔 또는 기존 시험 콘솔 화면을 재고 위반을 JSON 으로 쓴다.

  python -m checker.tests.console_ui.parts_worker --target demo --port 4901 --out 결과.json
  python -m checker.tests.console_ui.parts_worker --target g --screens G-01,G-02 --out 결과.json

브라우저가 없으면 검사 불능을 적고 종료 코드 2 로 끝난다(통과로 뭉개지 않는다).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import traceback
from collections import defaultdict
from pathlib import Path

from . import parts_rules
from .parts import WIDTHS, collect_states, install_timer_hold, open_state, set_theme


def _add(results: dict, screen: str, width: int, mode: str, states: dict, tries: int, meta: dict, dump: Path | None) -> int:
    for rule, lines in parts_rules.evaluate(screen, width, mode, states).items():
        results[rule].extend(lines)
    tally = meta.setdefault("kinds", {})
    for rec in states["base"]:
        k = parts_rules.kind_of(rec)
        if k:
            tally[k] = tally.get(k, 0) + 1
    if tries > 1:
        meta["notes"].append(f"{screen} {width} {mode}: 다시 그려져 {tries}번째 시도에서 잼")
    if dump:
        f = dump / f"{meta['target']}-{screen}-{width}-{mode}.json"
        f.write_text(json.dumps(states, ensure_ascii=False), encoding="utf-8")
    return len(states["base"])


def run_demo(br, port: int, state_dir: Path, dump: Path | None, results: dict) -> dict:
    from checker.tests.console_mockup.fake_console.demo import api_call, start_demo
    from checker.tests.console_ui import screens as S

    url, stop = start_demo(port, state_dir)
    meta = {"target": "demo", "screens": [], "renders": 0, "elements": 0, "notes": []}
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(f"127.0.0.1:{port}", 1)[1])
        if status != 302:
            raise RuntimeError(f"데모 로그인 주소가 쿠키를 주지 않았다: {status}")
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        br.set_cookie("harness_console", cookie, base)
        _, sessions, _ = api_call(port, "GET", "/api/sessions", cookie=cookie)
        sids = [s["id"] for s in sessions] or ["d1"]
        sid = sids[0]
        screens = [("today", "/"), ("session", f"/s/{sid}"), ("pipeline", "/pipeline"),
                   ("docs", "/docs"), ("troubles", "/troubles")]
        br.goto(base + "/")
        for name, path in screens:
            meta["screens"].append(name)
            for width, height in WIDTHS:
                for mode in ("light", "dark"):
                    br.set_viewport(width, height)
                    set_theme(br, mode)
                    br.goto(base + path)
                    S.settle(br, {})
                    states, tries = collect_states(br)
                    meta["elements"] += _add(results, name, width, mode, states, tries, meta, dump)
                    meta["renders"] += 1

        # 작은 창(PiP) 760×400 한 번
        meta["screens"].append("today-pip")
        br.set_viewport(760, 400)
        set_theme(br, "light")
        br.goto(base + "/")
        S.settle(br, {})
        states, tries = collect_states(br)
        meta["elements"] += _add(results, "today-pip", 760, "light", states, tries, meta, dump)
        meta["renders"] += 1

        # 알림 창 · 대화상자 · 펼친 고르기 목록(R4 확인)
        for action, name, paths in (("combo", "today-combo", ["/"]),
                                    ("notices", "today-notices", ["/"]),
                                    ("modal", "session-modal", [f"/s/{s}" for s in sids])):
            opened = False
            for path in paths:
                br.set_viewport(1440, 900)
                set_theme(br, "light")
                br.goto(base + path)
                S.settle(br, {})
                if open_state(br, action):
                    meta["screens"].append(name)
                    states, tries = collect_states(br)
                    meta["elements"] += _add(results, name, 1440, "light", states, tries, meta, dump)
                    meta["renders"] += 1
                    opened = True
                    break
            if not opened:
                meta["notes"].append(f"{name}: 화면에서 열지 못했다")
    finally:
        stop()
    return meta


def run_g(br, screens: list[str], dump: Path | None, results: dict) -> dict:
    from checker.tests.console_mockup.fake_console import lib, screens as scr
    from checker.tests.console_mockup.screen_config import SCREEN_CONFIG
    from checker.tests.console_ui import screens as S

    meta = {"target": "g", "screens": [], "renders": 0, "elements": 0, "notes": []}
    primed = False
    try:
        for screen in screens:
            cfg = SCREEN_CONFIG.get(screen, {})
            lib.start_server(first_run_done=not cfg.get("first_run"))
            api = lib.Api().login()
            path = scr.BUILDERS[screen](api)
            br.set_cookie("harness_console", api.cookie, lib.BASE)
            if not primed:
                # localStorage 는 출처가 한 번 열린 뒤에야 쓸 수 있다. 첫 화면을 Sauce 로 재지 않게 여기서 테마를 건다.
                br.goto(lib.BASE + path)
                set_theme(br, "light")
                primed = True
            meta["screens"].append(screen)
            for width, height in WIDTHS:
                for mode in ("light", "dark"):
                    br.set_viewport(width, height)
                    set_theme(br, mode)
                    if cfg.get("first_run"):
                        (lib.STATE / "first-run.json").unlink(missing_ok=True)
                        (lib.STATE / "folder-intro.json").unlink(missing_ok=True)
                    br.goto(lib.BASE + path)
                    S.wait_loaded(br)
                    if cfg.get("first_run"):
                        (lib.STATE / "first-run.json").unlink(missing_ok=True)
                        (lib.STATE / "folder-intro.json").unlink(missing_ok=True)
                        br.goto(lib.BASE + path)
                        S.wait_loaded(br)
                    S.apply_cfg(br, cfg)
                    states, tries = collect_states(br)
                    meta["elements"] += _add(results, screen, width, mode, states, tries, meta, dump)
                    meta["renders"] += 1
    finally:
        try:
            lib.stop_server()
        except Exception as e:  # noqa: BLE001 - 끄다 난 문제는 알리기만 한다
            meta["notes"].append(f"시험 콘솔을 끄지 못했다: {e}")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=("demo", "g"), required=True)
    ap.add_argument("--screens", default="", help="G 화면 목록(쉼표)")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--state-dir", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--dump", default="")
    a = ap.parse_args(argv)

    from checker.tests.console_mockup.cdp import Browser, find_browser

    out = Path(a.out)
    dump = Path(a.dump) if a.dump else None
    if dump:
        dump.mkdir(parents=True, exist_ok=True)
    exe = find_browser()
    if not exe:
        out.write_text(json.dumps({"unavailable": "헤드리스 브라우저를 못 찾았다", "target": a.target}, ensure_ascii=False), encoding="utf-8")
        print("검사 불능: 헤드리스 브라우저를 못 찾았다", file=sys.stderr)
        return 2

    results: dict = defaultdict(list)
    t0 = time.time()
    meta = {"target": a.target, "screens": [], "renders": 0, "elements": 0, "notes": []}
    try:
        with Browser(exe) as br:
            install_timer_hold(br)
            if a.target == "demo":
                port = a.port or 4901
                state = Path(a.state_dir) if a.state_dir else Path(tempfile.mkdtemp(prefix="console-kinds-demo-"))
                meta = run_demo(br, port, state, dump, results)
            else:
                todo = [s.strip() for s in a.screens.split(",") if s.strip()]
                meta = run_g(br, todo, dump, results)
    except Exception as e:  # noqa: BLE001 - 실패를 통과로 뭉개지 않고 기록한다
        meta["error"] = f"{type(e).__name__}: {e}"
        meta["trace"] = traceback.format_exc()[-3000:]
    meta["seconds"] = round(time.time() - t0, 1)
    meta["violations"] = {k: v for k, v in results.items()}
    out.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    bad = sum(len(v) for v in results.values())
    print(f"{a.target}: 화면 {len(meta['screens'])}, 회차 {meta['renders']}, 요소 {meta['elements']}, 위반 {bad}, {meta['seconds']}s",
          flush=True)
    if meta.get("error"):
        print("수집 실패: " + meta["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
