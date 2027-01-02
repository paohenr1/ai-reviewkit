"""Install and exercise a local plugin with a disposable Codex home and ledger."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from build_plugin import build
import review_hooks
from setup_codex import connect


def check(folder):
    codex = shutil.which("codex.cmd" if os.name == "nt" else "codex")
    if not codex:
        raise RuntimeError("Install the Codex CLI to check plugin discovery")
    home = folder / "home"
    home.mkdir()
    env = dict(os.environ, CODEX_HOME=str(home), INFERTRIM_HOME=str(folder / "state"), GIT_ALLOW_PROTOCOL="file")
    env.pop("OPENAI_API_KEY", None)
    env.pop("INFERTRIM_VAULT", None)
    market = folder / "market"
    books = folder / "Book Shop"
    books.mkdir()
    (books / "prices.py").write_text("cents = 125")
    other = folder / "weather"
    other.mkdir()
    (other / "forecast.py").write_text("rain = True")
    config = home / "config.toml"
    config.write_text("".join(f"[projects.{json.dumps(str(root))}]\ntrust_level='trusted'\n" for root in (books, other)))
    with patch.dict(os.environ, CODEX_HOME=str(home)):
        connect(True)
        review_hooks.install(home, review_hooks.read_config(home))
    with config.open("a") as f:
        for name in ("infertrim", "infertrim-hooks"):
            f.write(f"\n[mcp_servers.{name}.env]\nCODEX_HOME={json.dumps(str(home))}\nINFERTRIM_HOME={json.dumps(env['INFERTRIM_HOME'])}\n")
    companion = build(market)
    assert not (companion / "mcp.json").exists() and not (companion / "hooks").exists()

    def plugin(*args):
        subprocess.run([codex, "plugin", *args], cwd=folder, env=env, timeout=25, check=True)

    plugin("marketplace", "add", str(market))
    plugin("add", "infertrim@infertrim-local")
    proc = subprocess.Popen([codex, "app-server"], cwd=books, env=env, text=True, encoding="utf8",
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def call(method, **params):
        request = dict(method=method, params=params)
        if method != "initialized":
            request["id"] = 1
        proc.stdin.write(json.dumps(request) + "\n")
        proc.stdin.flush()
        if "id" in request:
            for line in proc.stdout:
                response = json.loads(line)
                if response.get("id") == 1:
                    assert "error" not in response, response.get("error")
                    return response["result"]
            raise RuntimeError("Codex exited during " + method)
        return None

    try:
        call("initialize", clientInfo=dict(name="infertrim_test", version="1"),
             capabilities=dict(experimentalApi=True))
        call("initialized")
        status = call("mcpServerStatus/list")
        servers = {s["name"]:s["tools"] for s in status["data"]}
        assert {"infertrim","infertrim-hooks"} <= set(servers), list(servers)
        assert set(servers["infertrim"]) == {"inspect","delegate","route","history","feedback","learn","recall"}
        hooks = call("hooks/list")["data"][0]["hooks"]
        assert sorted(h["eventName"] for h in hooks if h.get("server")=="infertrim-hooks") == ["postToolUse","stop","userPromptSubmit"]
        skills = {s["name"] for s in call("skills/list")["data"][0]["skills"]}
        assert {"infertrim:get-started","infertrim:infertrim-delegate"} <= skills
        thread = call("thread/start", cwd=str(books), ephemeral=True)["thread"]["id"]
        call("mcpServerStatus/list", threadId=thread)
        def tool(server, name, **args):
            result = call("mcpServer/tool/call",threadId=thread,server=server,tool=name,arguments=args)
            assert not result.get("isError"),result
            return json.loads(result["content"][0]["text"])
        task = "Check invoice rounding for fractional cents"
        rule = "When rounding invoices, sum fractional cents first to prevent cumulative drift."
        assert tool("infertrim","inspect",task=task,files=["prices.py"])["api_requests"] == 0
        assert tool("infertrim","delegate",task=task,files=["prices.py"])["status"] == "handoff"
        item = tool("infertrim","learn",lesson=dict(when="rounding invoices", action="sum fractional cents first",
                                                  prevents="cumulative drift"))
        assert not tool("infertrim","recall",task=task)["lessons"]
        tool("infertrim","feedback",id=item["id"],outcome="verified",verification="Fixture: two half cents rounded together yield one cent.")
        first = thread
        thread = call("thread/start", cwd=str(other), ephemeral=True)["thread"]["id"]
        call("mcpServerStatus/list", threadId=thread)
        assert tool("infertrim","inspect",task=task,files=["forecast.py"])["api_requests"] == 0
        assert not tool("infertrim","recall",task=task)["lessons"]
        thread = first
        event = dict(cwd=str(books),hook_event_name="UserPromptSubmit",session_id="trial",prompt=task)
        msg = tool("infertrim-hooks","notice",event=event)
        assert rule in msg["hookSpecificOutput"]["additionalContext"]
        hit = tool("infertrim","recall",task=task)
        assert hit["lessons"] == [rule]
        tool("infertrim","feedback",id=hit["lookup"],lesson_number=hit["lesson_numbers"][0],outcome="useful")
        assert tool("infertrim","history",view="memory")["week"]["useful_learned_rules"] == 1
        print("Passed: discovery, free preview, spending disabled, verified learning, isolation, reminder and rating")
    finally:
        proc.stdin.close()
        proc.wait(timeout=15)
    cached = list((home / "plugins/cache/infertrim-local/infertrim").glob("*/skills/*/SKILL.md"))
    assert len(cached) == 2
    assert not (cached[0].parents[2] / "mcp.json").exists()
    plugin("remove","infertrim@infertrim-local")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rk-") as folder:
        check(Path(folder).resolve())
