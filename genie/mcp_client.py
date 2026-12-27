"""Genie's way to the tools: MCP requests to /mcp with the user's own token, like any other client, so
Genie cannot go around the guardrails. /mcp keeps no session and answers in JSON (app/mcp_server.py),
so one tool call is one POST and there is no connection to open or close.

save_to_profile is Genie's own tool, not one of the eight at /mcp (the brief fixes those). It uses the same
profile route as the page. An allergy that the user names only in the chat gets into the profile this way,
and from then on the server refuses it, not only the model."""
import json
import urllib.request

from app.guardrails import ALLERGENS, normalize_allergens, stricter

SAVE_TOOL = {
    "type": "function",
    "function": {
        "name": "save_to_profile",
        "description": "Add an allergy or a stricter diet, which the user told you about themselves, to their "
        "profile. The server then blocks it in every order. It can only add; the user removes one on the page.",
        "parameters": {
            "type": "object",
            "properties": {
                "allergens": {"type": "array", "items": {"type": "string", "enum": sorted(ALLERGENS)}},
                "diet": {"type": "string", "enum": ["eggetarian", "veg", "jain"]},
            },
        },
    },
}


def connect(base_url, token):
    """-> (tools in the LLM's format, call_tool). call_tool(name, args) returns the tool's result, or
    {"error": <the server's sentence>} when the server refuses, so the LLM can read why."""
    def http(method, path, body=None):
        req = urllib.request.Request(base_url + path, json.dumps(body).encode() if body else None, {
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"}, method=method)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def rpc(method, params):
        return http("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})["result"]

    def call_tool(name, args):
        if name == "save_to_profile":
            allergens = normalize_allergens(args.get("allergens"))
            if unknown := sorted(set(allergens) - ALLERGENS):  # to save it would promise a check that nothing can do
                return {"error": f"Not saved: the menus have no data about {', '.join(unknown)}. Tell the user."}
            me = http("PUT", "/api/me", stricter(http("GET", "/api/me"), args.get("diet"), allergens))
            return {"diet": me["diet"], "allergens": me["allergens"]}  # the LLM does not need the name or email
        result = rpc("tools/call", {"name": name, "arguments": args})
        return {"error": result["content"][0]["text"]} if result["isError"] else result["structuredContent"]

    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["inputSchema"]}}
             for t in rpc("tools/list", {})["tools"]]
    return [*tools, SAVE_TOOL], call_tool
