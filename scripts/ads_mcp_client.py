#!/usr/bin/env python3
"""Minimal Ads MCP HTTP client for scheduled jobs."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


DEFAULT_URL = "https://ads-agent-api.p1staff.com/platform/mcp"


class AdsMCPError(RuntimeError):
    pass


class AdsMCPClient:
    def __init__(self, token: str, user_name: str | None = None, url: str | None = None) -> None:
        raw = (token or "").strip()
        if raw.lower().startswith("bearer "):
            raw = raw[7:].strip()
        if not raw:
            raise AdsMCPError("ADS_MCP_TOKEN is empty")
        self.token = raw
        self.user_name = (user_name or os.environ.get("ADS_USER_NAME") or "").strip()
        self.url = (url or os.environ.get("ADS_MCP_URL") or DEFAULT_URL).rstrip("/")
        self.session_id: str | None = None
        self._msg_id = 0

    def _next_id(self) -> int:
        self._msg_id += 1
        return self._msg_id

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.user_name:
            headers["x-ads-user-name"] = self.user_name
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self.session_id = sid
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise AdsMCPError(f"HTTP {exc.code}: {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            raise AdsMCPError(f"Network error: {exc}") from exc

        return self._parse_response(raw)

    def _parse_response(self, raw: str) -> dict[str, Any]:
        raw = raw.strip()
        if not raw:
            raise AdsMCPError("Empty MCP response")

        if raw.startswith("{"):
            data = json.loads(raw)
            if "error" in data:
                err = data["error"]
                raise AdsMCPError(f"MCP error {err.get('code')}: {err.get('message')}")
            return data

        last: dict[str, Any] | None = None
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk and chunk != "[DONE]":
                    last = json.loads(chunk)
        if last is None:
            raise AdsMCPError(f"Unparseable MCP response: {raw[:300]}")
        if "error" in last:
            err = last["error"]
            raise AdsMCPError(f"MCP error {err.get('code')}: {err.get('message')}")
        return last

    def initialize(self) -> None:
        self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "ua-report-dashboard", "version": "1.0.0"},
                },
            }
        )
        try:
            self._post(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                    "params": {},
                }
            )
        except AdsMCPError:
            pass

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        payload = result.get("result") or {}
        if payload.get("isError"):
            content = payload.get("content") or []
            texts = [c.get("text", "") for c in content if c.get("type") == "text"]
            raise AdsMCPError(texts[0][:500] if texts else f"{name} failed")
        content = payload.get("content") or []
        texts = [c.get("text", "") for c in content if c.get("type") == "text"]
        if not texts:
            if "structuredContent" in payload:
                return payload["structuredContent"]
            raise AdsMCPError(f"No text content in MCP result for {name}")
        text = "\n".join(texts).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
