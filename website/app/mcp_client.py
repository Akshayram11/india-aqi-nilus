"""Minimal MCP Streamable HTTP client for the dapp gateway (initialize, initialized, tools/call)."""
import json
import os
import threading

import httpx


class McpError(Exception):
    pass


def _parse_body(resp: httpx.Response):
    """The gateway answers JSON or an SSE stream; return the JSON-RPC message with our id."""
    ctype = resp.headers.get("content-type", "")
    text = resp.text
    if "text/event-stream" in ctype or text.lstrip().startswith(("event:", "data:")):
        last = None
        for line in text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    try:
                        last = json.loads(payload)
                    except ValueError:
                        continue
        if last is None:
            raise McpError("empty event stream from the tool gateway")
        return last
    if not text.strip():
        return {}
    try:
        return json.loads(text)
    except ValueError:
        raise McpError(f"unreadable answer from the tool gateway (HTTP {resp.status_code})")


class McpClient:
    def __init__(self, base_url: str | None = None, key: str | None = None, tool: str = "dataproduct-mcp"):
        base = base_url or os.environ.get("DAPP_TOOLS_URL", "")
        self.key = key or os.environ.get("DAPP_LLM_KEY", "")
        if not base or not self.key:
            raise McpError("The tool gateway is not configured (DAPP_TOOLS_URL / DAPP_LLM_KEY missing).")
        base = base.rstrip("/")
        self.url = f"{base}/{tool}"
        self.tenant = base.rsplit("/", 1)[-1]
        self._sessions: dict[str, str] = {}
        self._lock = threading.Lock()
        self._id = 0
        self._http = httpx.Client(timeout=60.0)

    def _headers(self, user: str, session: str | None = None) -> dict:
        h = {"Authorization": f"Bearer {self.key}", "x-dapp-user": user or "anonymous",
             "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if session:
            h["mcp-session-id"] = session
        return h

    def _next_id(self) -> int:
        with self._lock:
            self._id += 1
            return self._id

    def _open(self, user: str) -> str:
        r = self._http.post(self.url, headers=self._headers(user), json={
            "jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "india-aqi-site", "version": "1"}}})
        if r.status_code >= 400:
            raise McpError(f"tool gateway refused the connection (HTTP {r.status_code})")
        session = r.headers.get("mcp-session-id", "")
        _parse_body(r)
        self._http.post(self.url, headers=self._headers(user, session),
                        json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._sessions[user] = session
        return session

    def call(self, name: str, arguments: dict, user: str = "anonymous"):
        """Call one tool and return its result (parsed JSON when the text is JSON, else the text)."""
        for attempt in (1, 2):
            session = self._sessions.get(user) or self._open(user)
            try:
                r = self._http.post(self.url, headers=self._headers(user, session), json={
                    "jsonrpc": "2.0", "id": self._next_id(), "method": "tools/call",
                    "params": {"name": name, "arguments": arguments}})
            except httpx.HTTPError as e:
                raise McpError(f"could not reach the tool gateway: {e.__class__.__name__}")
            if r.status_code == 404 and attempt == 1:     # session expired: open a new one once
                self._sessions.pop(user, None)
                continue
            if r.status_code >= 400:
                raise McpError(f"tool gateway answered HTTP {r.status_code}")
            msg = _parse_body(r)
            if "error" in msg:
                raise McpError(str(msg["error"].get("message", msg["error"])))
            result = msg.get("result", {})
            if result.get("structuredContent"):
                return result["structuredContent"]
            text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
            if result.get("isError"):
                raise McpError(text or "the tool reported an error")
            try:
                return json.loads(text)
            except ValueError:
                return text
        raise McpError("tool session could not be opened")
