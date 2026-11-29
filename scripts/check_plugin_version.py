"""checker.yml 이 부르는 얇은 진입점. PR 이 plugin.json version 을 바꾸지 않았는지 본다. 판정은 `checker.plugin_version` 에 있다(#136, #1089)."""
from __future__ import annotations

from checker.plugin_version import main

if __name__ == "__main__":
    raise SystemExit(main())
