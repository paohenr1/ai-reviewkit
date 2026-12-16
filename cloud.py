"""Opt-in Cloudflare ledger client. Provider keys stay local. Explicit archives include evidence text."""
import hashlib
import json
from pathlib import Path
import re
import secrets
import urllib.error
import urllib.request

import engine

CONFIG = Path.home() / ".local-review" / "cloudflare.json"


def provision(url):
    if not re.fullmatch(r"https://[a-z0-9.-]+", url):
        raise ValueError("Use the HTTPS Worker origin without a trailing slash")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    with CONFIG.open("x", encoding="utf8") as f:
        json.dump(dict(origin=url, token=token), f)
    CONFIG.chmod(0o600)
    return hashlib.sha256(token.encode()).hexdigest()


def request(project, action, data=None):
    if not re.fullmatch(r"[a-z0-9-]{1,64}", project):
        raise ValueError("Choose a lowercase project slug")
    cfg = json.loads(CONFIG.read_text(encoding="utf8"))
    origin = cfg["origin"]
    if not re.fullmatch(r"https://[a-z0-9.-]+|http://127\.0\.0\.1:[0-9]+", origin):
        raise ValueError("Invalid Worker origin")
    url = f"{origin}/projects/{project}/{action}"
    if data is not None and not isinstance(data, bytes):
        data = engine.encode(data).encode()
    req = urllib.request.Request(url, data=data,
        headers={"User-Agent": "AI-ReviewKit/1.0", "Authorization": "Bearer " + cfg["token"], "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(engine.NoRedirect()).open(req, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        if err.code == 409:
            raise ValueError("Cloud conflict. Check the budget, existing holds and latest decisions.") from None
        raise ValueError(f"Cloud request stopped (HTTP {err.code})") from None


def show(project, key):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise ValueError("Invalid review ID")
    rounds = request(project, "show/" + key)
    history = rounds[0].pop("decision_history")
    for r in rounds[1:]:
        for n in (r["result"] or {}).get("verified", []):
            reason = next(ev["reason"] for ev in reversed(history) if ev["finding"] == n)
            history.append(dict(finding=n, status="resolved", reason=reason, at=r["settled"]))
    return dict(id=key, rounds=rounds, decision_history=history)


def export(project, path):
    seen = set()
    page = "history"
    with path.open("x", encoding="utf8") as output:
        while rows := request(project, page):
            for row in rows:
                if row["id"] not in seen:
                    rec = show(project, row["id"])
                    output.write(engine.encode(dict(version=1, project=project, **rec)) + "\n")
                    seen.add(row["id"])
            page = "history?before=" + str(rows[-1]["cursor"])
    return dict(reviews=len(seen), path=str(path))


def settle(project, record):
    current = record["rounds"][-1]
    if current["status"] in ("needs_reconciliation", "incomplete"):
        if not current.get("response_id") or not current.get("cache_accounted"):
            raise ValueError("Cannot settle without confirmed usage")
        cost = engine.charge(record["spec"]["model"], current, cache=record["spec"].get("cache", False))
        if not 0 < cost <= current["reserve"] or cost != current.get("cost"):
            raise ValueError("Charge does not match the saved usage and reservation")
        return request(project, "settle/" + record["id"], dict(
            round=len(record["rounds"]), digest=current["digest"], actual=cost, incomplete=True))
    if current["status"] != "complete":
        raise ValueError("Cannot sync without confirmed usage")
    if record["spec"]["role"] == "develop":
        result = {"action": record["spec"]["action"]}
    else:
        result = {k: current["result"][k] for k in ("findings", "verified")}
    return request(project, "settle/" + record["id"], dict(
        round=len(record["rounds"]), digest=current["digest"], actual=current["cost"],
        result=result))
