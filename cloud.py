"""Opt-in Cloudflare ledger client. Provider keys stay local. Shared rounds can include finding excerpts."""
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


class ReservationConflict(ValueError):
    pass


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
        if err.code == 409 and action.startswith("reserve"):
            raise ReservationConflict("Cloud conflict. Shared budget or reservation unavailable") from None
        if err.code == 409:
            raise ValueError("Cloud conflict. Check the budget, existing holds and latest decisions.") from None
        raise ValueError(f"Cloud request stopped (HTTP {err.code})") from None


def notes(project):
    records = []
    page = "notes"
    while rows := request(project, page):
        for row in rows:
            digest = engine.fingerprint(row["note"])
            if digest[:16] != row["id"]:
                raise ValueError("Shared note fingerprint mismatch")
            records.append(dict(row, confirm=digest))
        if len(rows) < 25:
            break
        page = "notes?before=" + str(rows[-1]["cursor"])
    return records


def sync_tag(note):
    match = re.fullmatch(r"reviewkit/(verified|retired)/([a-f0-9]{16})(?:/([0-9]{1,12}))?", note["summary"])
    if not match or len(note["lessons"]) != 1:
        return None
    state, origin, version = match.groups()
    # Original verified and retired notes are revisions 0 and 1.
    revision = int(version) if version else int(state == "retired")
    if bool(revision % 2) != (state == "retired"):
        raise ValueError("Invalid lesson revision")
    return origin, revision


def split_notes(project):
    feedback, curated = {}, []
    for row in notes(project):
        note = row["note"]
        tag = sync_tag(note)
        if not tag:
            curated.append(row)
            continue
        origin, revision = tag
        if origin in feedback:
            previous, saved = feedback[origin]
            if any(note[k] != saved[k] for k in ("lessons", "domain", "evidence")):
                raise ValueError("Conflicting versions of a shared lesson")
            if previous >= revision:
                continue
        feedback[origin] = (revision, note)
    return feedback, curated


def catalog(project):
    """One read-only inventory. Keep the separate grants and verify each signed-off source."""
    import review_memory
    feedback, curated = split_notes(project)
    rows = [dict(origin=origin, title="Feedback", status="retired" if revision % 2 else "verified", text=note["lessons"][0])
            for origin, (revision, note) in feedback.items()]
    for row in curated:
        rows.extend(dict(origin="note:"+row["id"], title=row["note"]["summary"], status="reviewed", text=text)
                    for text in row["note"]["lessons"])
    for entry in request(project, "memory"):
        pin = entry["digest"]
        content = request(project, "memory/" + pin)["content"].encode()
        for key, (_, data) in review_memory.lesson_set(content, pin).items():
            case = json.loads(data)
            rows.append(dict(origin=f"collection:{pin}:{key}", title=case["title"],
                             status=case["status"], text=case["check"]))
    return rows


def sync_lessons(db, project, *, namespace=None):
    """Exchange feedback only. Newer revisions win, including explicit restores."""
    namespace = namespace or "cloud:" + project
    remote, _ = split_notes(project)
    pending = []
    db.execute("BEGIN IMMEDIATE")
    with db:
        local = set()
        for number, origin, domain, text, evidence, revision in db.execute("""
                SELECT id,origin,domain,text,evidence,coalesce(revision,retired IS NOT NULL)
                FROM lessons LEFT JOIN lesson_versions ON lesson_id=id
                WHERE project=? AND basis IN ('feedback','synced','deleted')""", (namespace,)):
            local.add(origin)
            if text is None:
                continue
            if origin in remote:
                other, note = remote[origin]
                if (domain, text, evidence) != (note["domain"], note["lessons"][0], note["evidence"]):
                    raise ValueError("Conflicting shared lesson identity")
                if other > revision:
                    db.execute("UPDATE lessons SET retired=CASE WHEN ? THEN CURRENT_TIMESTAMP END WHERE id=?",
                               (other % 2, number))
                    db.execute("INSERT OR REPLACE INTO lesson_versions VALUES(?,?)", (number, other))
                    if not other % 2:
                        db.execute("DELETE FROM replacements WHERE original=?", (number,))
                if other >= revision:
                    continue
            state = "retired" if revision % 2 else "verified"
            suffix = f"/{revision}" if revision > 1 else ""
            pending.append(dict(domain=domain, summary=f"reviewkit/{state}/{origin}{suffix}",
                                evidence=evidence, lessons=[text]))
        for origin, (revision, note) in remote.items():
            db.execute("DELETE FROM candidates WHERE project=? AND origin=?", (namespace, origin))
            if origin in local:
                continue
            added = db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                SELECT ?,?,0,?,?,'synced',? WHERE NOT EXISTS
                (SELECT 1 FROM lessons WHERE project=? AND domain=? AND text=?)""",
                (namespace,note["domain"],origin,note["lessons"][0],note["evidence"],
                 namespace,note["domain"],note["lessons"][0]))
            if added.rowcount and revision:
                db.execute("INSERT INTO lesson_versions VALUES(?,?)", (added.lastrowid, revision))
                if revision % 2:
                    db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP WHERE id=?", (added.lastrowid,))
    for note in pending:
        request(project, "notes/" + engine.fingerprint(note)[:16], note)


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
