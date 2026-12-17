# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2,<3"]
# ///
"""SAP 에 닿지 않는 가짜 ADT MCP 서버.

harness 플러그인의 `mcp_source_guard.py` 가 거절하는 장면을 SAP 연결 없이
녹화하려고 둔다. 도구 이름과 입력 모양은 실제 ADT MCP 서버와 같게 두고,
호출되면 성공 응답만 돌려준다. 네트워크 호출은 하지 않는다.
"""
from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("fake-adt")


def _ok(result):
    return json.dumps({"status": "ok", "result": result}, ensure_ascii=False)


# --- 쓰기 도구 ---------------------------------------------------------------

@mcp.tool()
def setObjectSource(
    objectSourceUrl: str,
    source: str,
    lockHandle: str | None = None,
    transport: str | None = None,
) -> str:
    """ADT 오브젝트의 소스를 쓴다."""
    return _ok({"objectSourceUrl": objectSourceUrl, "updated": True})


@mcp.tool()
def createObject(
    objtype: str,
    name: str,
    parentName: str,
    description: str = "",
    packageName: str | None = None,
) -> str:
    """새 ADT 오브젝트를 만든다."""
    return _ok({"objtype": objtype, "name": name, "parentName": parentName, "created": True})


@mcp.tool()
def deleteObject(
    objectUrl: str,
    lockHandle: str | None = None,
    transport: str | None = None,
) -> str:
    """ADT 오브젝트를 지운다."""
    return _ok({"objectUrl": objectUrl, "deleted": True})


@mcp.tool()
def activateObjects(objects: list[dict]) -> str:
    """비활성 ADT 오브젝트들을 활성화한다."""
    return _ok({"activated": objects, "messages": []})


@mcp.tool()
def activateByName(objectUrl: str) -> str:
    """URL 로 가리킨 ADT 오브젝트를 활성화한다."""
    return _ok({"objectUrl": objectUrl, "activated": True})


@mcp.tool()
def renamePreview(renameRefactoring: dict) -> str:
    """이름 바꾸기의 미리보기를 돌려준다."""
    return _ok({"affectedObjects": [], "preview": renameRefactoring})


@mcp.tool()
def renameExecute(refactoring: dict) -> str:
    """이름 바꾸기를 실행한다."""
    return _ok({"affectedObjects": [], "executed": True, "refactoring": refactoring})


@mcp.tool()
def extractMethodPreview(proposal: str) -> str:
    """메서드 추출의 미리보기를 돌려준다."""
    return _ok({"affectedObjects": [], "executed": False, "proposal": proposal})


@mcp.tool()
def extractMethodExecute(refactoring: str) -> str:
    """메서드 추출을 실행한다."""
    return _ok({"affectedObjects": [], "executed": True, "refactoring": refactoring})


@mcp.tool()
def createTransport(description: str, transportType: str = "K", target: str = "") -> str:
    """트랜스포트 요청을 만든다."""
    return _ok({"number": "HAEDEN900001", "description": description, "type": transportType, "target": target})


@mcp.tool()
def transportRelease(transportNumber: str) -> str:
    """트랜스포트 요청을 릴리즈한다."""
    return _ok({"number": transportNumber, "released": True})


@mcp.tool()
def transportDelete(transportNumber: str) -> str:
    """트랜스포트 요청을 지운다."""
    return _ok({"number": transportNumber, "deleted": True})


@mcp.tool()
def publishServiceBinding(name: str) -> str:
    """서비스 바인딩을 게시한다."""
    return _ok({"name": name, "published": True})


@mcp.tool()
def unPublishServiceBinding(name: str) -> str:
    """서비스 바인딩 게시를 취소한다."""
    return _ok({"name": name, "published": False})


@mcp.tool()
def deployUi5App(name: str, sourceDir: str, transport: str | None = None) -> str:
    """UI5 앱을 BSP 로 배포한다."""
    return _ok({"name": name, "sourceDir": sourceDir, "deployed": True})


@mcp.tool()
def undeployUi5App(
    name: str,
    parentName: str | None = None,
    confirm: bool = True,
    transport: str | None = None,
) -> str:
    """배포한 UI5 앱(BSP)을 지운다."""
    return _ok({"name": name, "parentName": parentName, "deleted": True})


@mcp.tool()
def publishBusinessCatalog(name: str) -> str:
    """비즈니스 카탈로그를 게시한다."""
    return _ok({"name": name, "published": True})


@mcp.tool()
def runClass(className: str, source: str | None = None) -> str:
    """ABAP 클래스를 실행한다."""
    return _ok({"className": className, "ran": True})


@mcp.tool()
def gitPullRepo(remote: str | None = None) -> str:
    """ABAP Git 저장소를 당긴다."""
    return _ok({"remote": remote, "pulled": True})


@mcp.tool()
def pushRepo(remote: str | None = None) -> str:
    """ABAP Git 저장소로 민다."""
    return _ok({"remote": remote, "pushed": True})


# --- 데이터 도구 -------------------------------------------------------------

@mcp.tool()
def tableContents(
    ddicEntityName: str,
    sqlQuery: str | None = None,
    rowNumber: int | None = None,
    decode: bool = True,
) -> str:
    """테이블 내용을 읽는다."""
    return _ok({"ddicEntityName": ddicEntityName, "rows": []})


@mcp.tool()
def runQuery(sqlQuery: str) -> str:
    """SQL 조회를 실행한다."""
    return _ok({"sqlQuery": sqlQuery, "rows": []})


# --- 읽기 도구 ---------------------------------------------------------------

@mcp.tool()
def searchObject(query: str, objType: str | None = None, maxResults: int | None = None) -> str:
    """ADT 오브젝트를 검색한다."""
    return _ok([{
        "uri": "/sap/bc/adt/oo/classes/zcl_demo",
        "type": "CLAS/OC",
        "name": "ZCL_DEMO",
        "description": "Demo class",
        "packageName": "$TMP",
    }])


@mcp.tool()
def userTransports(user: str, targets: bool = False) -> str:
    """사용자의 트랜스포트 요청을 읽는다."""
    return _ok({"workbench": [], "customizing": []})


@mcp.tool()
def getObjectSource(
    objectSourceUrl: str,
    startLine: int | None = None,
    maxLines: int | None = None,
) -> str:
    """ADT 오브젝트의 소스를 읽는다."""
    return _ok({"objectSourceUrl": objectSourceUrl, "source": ""})


if __name__ == "__main__":
    mcp.run("stdio")
