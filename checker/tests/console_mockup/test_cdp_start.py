"""브라우저 없이 도는 DevToolsActivePort 읽기 시험(#1087).

브라우저는 디버그 포트 파일을 먼저 만들고 내용은 나중에 쓴다. 생긴 직후에 읽으면 빈
문자열이라, 예전 코드(`read_text().split()[0]`)는 `IndexError` 로 수집 픽스처 전체를 죽였다.
"""
from __future__ import annotations

import os
import threading
import time

import pytest

from checker.tests.console_mockup import cdp
from checker.tests.console_mockup.cdp import _read_devtools_port


def test_waits_until_port_content_is_written(tmp_path):
    port_file = tmp_path / "DevToolsActivePort"
    port_file.write_text("")

    def write_later():
        time.sleep(0.3)
        port_file.write_text("12345\n/devtools/browser/x")

    t = threading.Thread(target=write_later)
    t.start()
    try:
        assert _read_devtools_port(port_file, time.time() + 5) == "12345"
    finally:
        t.join()


def test_empty_file_until_deadline_is_runtime_error(tmp_path):
    port_file = tmp_path / "DevToolsActivePort"
    port_file.write_text("")
    end = time.time() + 0.5
    with pytest.raises(RuntimeError) as excinfo:
        _read_devtools_port(port_file, end)
    assert type(excinfo.value) is RuntimeError  # IndexError 가 아니다
    assert "DevToolsActivePort" in str(excinfo.value)
    assert time.time() >= end


def test_old_read_style_reproduces_index_error(tmp_path):
    port_file = tmp_path / "DevToolsActivePort"
    port_file.write_text("")
    with pytest.raises(IndexError):  # 고치기 전 코드의 읽기 방식
        port_file.read_text().split()[0]


@pytest.mark.skipif(os.name != "posix", reason="부모 재지정(ppid 1)은 POSIX 에만 있다")
def test_reap_orphans_kills_only_parentless_test_browsers(monkeypatch):
    """강제로 끊긴 시험이 남긴 브라우저(ppid 1, 시험 프로필)만 끄고, 살아 있는 작업자의 브라우저·도우미·사용자 크롬은 둔다."""
    import tempfile as _t
    prof = os.path.join(_t.gettempdir(), cdp.PROFILE_PREFIX)
    ps = "\n".join([
        f"101 1 /Applications/Chrome --headless=new --user-data-dir={prof}abc about:blank",   # 고아: 끈다
        f"102 555 /Applications/Chrome --headless=new --user-data-dir={prof}def about:blank",  # 작업자가 살아 있음
        f"103 1 /Applications/Chrome Helper --type=renderer --user-data-dir={prof}abc",        # 도우미: 본 프로세스와 같이 꺼진다
        "104 1 /Applications/Google Chrome",                                                   # 사용자 크롬
        "105 1 /Applications/Chrome --user-data-dir=/Users/x/other-profile",
    ])
    sent = []
    monkeypatch.setattr(cdp.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    assert cdp.reap_orphans(ps) == [101]
    assert sent == [(101, 15)]
