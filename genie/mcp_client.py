"""Genie's way to the tools: MCP requests to /mcp with the user's own token, like any other client, so
Genie cannot go around the guardrails. /mcp keeps no session and answers in JSON (app/mcp_server.py),
so one tool call is one POST and there is no connection to open or close."""
import json
import urllib.request


def connect(base_url, token):
    """-> (tools in the LLM's format, call_tool). call_tool(name, args) returns the tool's result, or
    {"error": <the server's sentence>} when the server refuses, so the LLM can read why."""
    def rpc(method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(f"{base_url}/mcp", body, {
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]

    def call_tool(name, args):
        result = rpc("tools/call", {"name": name, "arguments": args})
        return {"error": result["content"][0]["text"]} if result["isError"] else result["structuredContent"]

    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["inputSchema"]}}
             for t in rpc("tools/list", {})["tools"]]
    return tools, call_tool
