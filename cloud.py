"""Opt-in Cloudflare ledger client. Provider keys stay local. Shared rounds can include finding excerpts."""
import hashlib
import json
from pathlib import Path
import re
import secrets
import urllib.error
import urllib.request

import engine

CONFIG = Path.home() / ".infertrim" / "cloudflare.json"
_bank_snapshot = None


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


def _read_bank(opener, req, token):
    global _bank_snapshot
    scope = (req.full_url, hashlib.sha256(token.encode()).digest())
    cached = _bank_snapshot
    if cached and cached[0] == scope:
        req.add_header("If-None-Match", cached[1])
    else:
        cached = None
    try:
        with opener.open(req, timeout=3) as response:
            body = response.read()
            result = json.loads(body)
            tag = response.headers.get("ETag")
            _bank_snapshot = (scope, tag, body) if tag else None
            return result
    except urllib.error.HTTPError as err:
        if err.code == 304 and cached and err.headers.get("ETag") == cached[1]:
            err.close()
            return json.loads(cached[2])
        raise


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
        headers={"User-Agent": "InferTrim/1.0", "Authorization": "Bearer " + cfg["token"], "Content-Type": "application/json"})
    opener = urllib.request.build_opener(engine.NoRedirect())
    try:
        if action == "bank?state=1" and data is None:
            return _read_bank(opener, req, cfg["token"])
        with opener.open(req, timeout=3 if action.startswith("bank") else 20) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        err.close()
        if err.code == 412 and action.startswith("reserve"):
            raise ReservationConflict("Cloud pricing changed. No funds held. Update InferTrim and prepare again.") from None
        if err.code == 409 and action.startswith("reserve"):
            raise ReservationConflict("Cloud conflict. Shared budget or reservation unavailable") from None
        if err.code == 409:
            raise ValueError("Cloud conflict. Check the budget, existing holds and latest decisions.") from None
        if data is None and err.code in (401, 403):
            raise PermissionError(f"Cloud read denied (HTTP {err.code})") from None
        if err.code >= 500:
            raise OSError(f"Cloud unavailable (HTTP {err.code})") from None
        raise ValueError(f"Cloud request stopped (HTTP {err.code})") from None


def bank_number(text):
    return 2**52 + int(engine.fingerprint(text)[:13], 16)


def lesson_scope(db, namespace, sync, *, refresh=False):
    if not sync or not namespace.startswith("cloud:"):
        return "local"
    return "bank" if load_bank(db, namespace.removeprefix("cloud:"), refresh=refresh) else "offline"


def load_bank(db, project, *, refresh=False):
    """One connection, one snapshot. Offline, omit guidance whose state cannot be checked."""
    if db.execute("SELECT 1 FROM sqlite_temp_master WHERE name='bank'").fetchone():
        if not refresh:
            return True
        db.execute("DROP TABLE temp.bank")
    try:
        rules = request(project, "bank?state=1")
    except (OSError, ValueError):
        db.execute("DROP VIEW IF EXISTS temp.available_lessons")
        db.execute("""CREATE TEMP VIEW available_lessons AS
            SELECT id,project,text,retired,shared FROM project_lessons
            WHERE basis NOT IN ('collection','feedback','synced','reviewed_note')""")
        return False
    rows = {}
    for rule in rules:
        text = rule["text"]
        if isinstance(text, str) and 0 < len(text) <= 600 and not engine.sensitive(text):
            rows[text] = (bank_number(text), "cloud:" + project, text, rule.get("restored") is True)
    db.executescript("""
        CREATE TEMP TABLE bank(id INTEGER PRIMARY KEY, project TEXT, text TEXT, restored INTEGER);
        DROP VIEW temp.available_lessons;
        CREATE TEMP VIEW available_lessons AS
          SELECT id,project,text,retired,shared FROM project_lessons
          WHERE basis NOT IN ('collection','feedback','synced','reviewed_note')
          UNION ALL
          SELECT id,project,text,NULL,0 FROM bank b
          WHERE NOT EXISTS (SELECT 1 FROM project_lessons l WHERE l.project=b.project
            AND l.text=b.text AND l.basis!='collection' AND (l.basis NOT IN ('feedback','synced','reviewed_note')
              OR (l.retired IS NOT NULL AND NOT b.restored)));
    """)
    db.executemany("INSERT INTO bank VALUES(?,?,?,?)", rows.values())
    return True


def notes(project, previous=()):
    records = []
    page = "notes"
    while rows := request(project, page):
        for row in rows:
            digest = engine.fingerprint(row["note"])
            if digest[:16] != row["id"]:
                raise ValueError("Shared note fingerprint mismatch")
            if previous and row["cursor"] == previous[0]["cursor"] and digest == previous[0]["confirm"]:
                return records + previous
            note = {k: row["note"][k] for k in ("summary", "evidence", "lessons")}
            records.append(dict(row, note=note, confirm=digest))
        if len(rows) < 25:
            break
        page = "notes?before=" + str(rows[-1]["cursor"])
    return records


def sync_tag(note):
    match = re.fullmatch(r"infertrim/(verified|retired)/([a-f0-9]{16})(?:/([0-9]{1,12}))?", note["summary"])
    if not match or len(note["lessons"]) != 1:
        return None
    state, origin, version = match.groups()
    revision = int(version) if version else int(state == "retired")
    if bool(revision % 2) != (state == "retired"):
        raise ValueError("Invalid lesson revision")
    return origin, revision


def split_notes(project, snapshot=None):
    """Reuse the verified tail of this project's append-only history within one publication."""
    feedback, curated = {}, []
    rows = notes(project, snapshot) if snapshot else notes(project)
    if snapshot is not None and not snapshot:
        snapshot.extend(rows)
    for row in rows:
        note = row["note"]
        tag = sync_tag(note)
        if not tag:
            curated.append(row)
            continue
        origin, revision = tag
        if origin in feedback:
            previous, saved = feedback[origin]
            if any(note[k] != saved[k] for k in ("lessons", "evidence")):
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


def publish(project, note):
    key = engine.fingerprint(note)[:16]
    response = request(project, "notes/" + key, note)
    if response.get("duplicate") is True and (tag := sync_tag(note)) and tag[1] == 0:
        return None if response.get("confirmed") == key else False
    if response.get("id") != key:
        raise ValueError("D1 did not confirm the lesson")
    return True


def feedback_note(origin, revision, text, evidence):
    state = "retired" if revision % 2 else "verified"
    suffix = f"/{revision}" if revision > 1 else ""
    return dict(summary=f"infertrim/{state}/{origin}{suffix}", evidence=evidence, lessons=[text])


def decisions(rows):
    """D1 returns newest first. Decision notes contain no recall text."""
    latest = {}
    for row in rows:
        note = row["note"]
        match = re.fullmatch(r"infertrim/state/([a-z0-9-]+)/(\d+)", note["summary"])
        if match and not note["lessons"]:
            key, revision = match.groups()
            value = json.loads(note["evidence"])
            if key == "collections":
                if not isinstance(value, list) or not all(isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin)
                                                          for pin in value):
                    raise ValueError("Invalid D1 collection selection")
            elif key.startswith("lesson-") and value is not bool(int(revision) % 2):
                raise ValueError("Invalid D1 lesson state")
            latest.setdefault(key, (int(revision), value))
    return latest


def record(project, key, value, states):
    revision, previous = states.get(key, (0, None))
    if previous != value:
        publish(project, dict(summary=f"infertrim/state/{key}/{revision + 1}",
                              evidence=json.dumps(value), lessons=[]))


def change_status(db, namespace, number, retired):
    project = namespace.removeprefix("cloud:")
    origin, text, evidence, basis, revision = db.execute("""
        SELECT origin,text,evidence,basis,coalesce(revision,0)
        FROM lessons LEFT JOIN lesson_versions ON lesson_id=id WHERE project=? AND id=?""",
        (namespace, number)).fetchone()
    remote, curated = split_notes(project)
    legacy_restore = basis in ("collection", "reviewed_note") and not retired and revision == 0
    if not legacy_restore and bool(revision % 2) == retired:
        raise ValueError("Local lesson state changed. Sync before editing.")
    if basis in ("feedback", "synced"):
        current, note = remote.get(origin, (-1, None))
        if current != revision or note != feedback_note(origin, current, text, evidence):
            raise ValueError("Cloud lesson changed. Sync before editing.")
        publish(project, feedback_note(origin, current + 1, text, evidence))
    else:
        states = decisions(curated)
        key = "lesson-" + engine.fingerprint([origin, text])
        if states.get(key, (0, False))[0] != revision:
            raise ValueError("Cloud lesson changed. Sync before editing.")
        if legacy_restore:
            publish(project, dict(summary=f"infertrim/state/{key}/2",
                                  evidence="false", lessons=[]))
            set_revision(db, number, 2)
            return
        record(project, key, retired, states)
    set_revision(db, number, revision + 1)


def cache_note(db, namespace, row):
    note = row["note"]
    origin = "note:" + row["id"]
    count = 0
    for text in note["lessons"]:
        count += db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence)
            SELECT ?,0,?,?,'reviewed_note',? WHERE NOT EXISTS
            (SELECT 1 FROM lessons WHERE project=? AND ((basis!='collection' AND text=?) OR origin=?))""",
            (namespace, origin, text, note["evidence"], namespace,
             text, origin + ":" + engine.fingerprint(text))).rowcount
    return count


def publish_queued(project, queued):
    snapshot = [] if queued else None
    remote, curated = split_notes(project, snapshot)
    submitted, duplicates = set(), {}
    if not queued:
        return remote, curated, submitted, duplicates
    attempted = False
    known = {n["lessons"][0] for _, n in remote.values()}
    for origin, text, evidence in queued:
        if origin not in remote and text not in known:
            attempted = True
            result = publish(project, feedback_note(origin, 0, text, evidence))
            if result is None:
                duplicates[origin] = None
            elif result:
                submitted.add(origin)
                known.add(text)
    if attempted:
        remote, curated = split_notes(project, snapshot)
    owners = {n["lessons"][0]: key for key, (_, n) in remote.items()}
    for origin, text, _ in queued:
        if origin not in remote and text in owners:
            duplicates[origin] = owners[text]
        elif origin not in duplicates and (origin not in remote or remote[origin][1]["lessons"] != [text]):
            raise ValueError("D1 did not confirm the candidate")
    return remote, curated, submitted, duplicates


def sync_lessons(db, project):
    """Only explicit, verified candidates can publish. Cached rows never upload."""
    namespace = "cloud:" + project
    version = db.execute("PRAGMA data_version").fetchone()
    queued = db.execute("""SELECT origin,lesson,verification FROM candidates
        WHERE project=? AND verification IS NOT NULL""", (namespace,)).fetchall()
    remote, curated, submitted, duplicates = publish_queued(project, queued)

    import review_memory
    states = decisions(curated)
    approved = [row for row in curated if row["note"]["lessons"] and
                states.get("note-" + row["id"], (0, None))[1] == row["confirm"]]
    pins = states.get("collections", (0, None))[1]
    collection = None
    if pins and review_memory.guidance(db, namespace)[2] != pins:
        collection = review_memory.load_collection(pins, project)

    db.execute("BEGIN IMMEDIATE")
    with db:
        if db.execute("PRAGMA data_version").fetchone() != version:
            raise OSError("Local history changed during refresh. Retry sync.")
        candidates = db.execute("SELECT origin FROM candidates WHERE project=?", (namespace,)).fetchall()
        db.executemany("DELETE FROM candidates WHERE project=? AND origin=?",
                       [(namespace, origin) for origin, in candidates if origin in remote or origin in duplicates])
        if collection:
            review_memory.index_collection(db, namespace, *collection)
        elif pins == []:
            db.execute("DELETE FROM guidance WHERE project=?", (namespace,))
        for row in approved:
            cache_note(db, namespace, row)
        for number, origin, text in db.execute("""SELECT id,origin,text FROM project_lessons
                WHERE project=? AND basis IN ('collection','reviewed_note')""", (namespace,)):
            key = "lesson-" + engine.fingerprint([origin, text])
            if key in states:
                set_revision(db, number, states[key][0])
        reconcile_feedback(db, namespace, remote, submitted)
    return duplicates


def reconcile_feedback(db, namespace, remote, submitted):
    local = {}
    for origin, number, text, proof, retired, version, replacement in db.execute("""
            SELECT origin,id,text,evidence,retired IS NOT NULL,revision,replacement FROM lessons
            LEFT JOIN lesson_versions ON lesson_id=id LEFT JOIN replacements ON original=id
            WHERE project=? AND basis IN ('feedback','synced','deleted')""", (namespace,)):
        if origin in remote:
            local[origin] = number, text, proof, retired, version, replacement
        elif text is not None and not retired:
            db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP WHERE id=?", (number,))
    for origin, (revision, note) in remote.items():
        text, evidence = note["lessons"][0], note["evidence"]
        if origin in local:
            number, saved, proof, retired, version, replacement = local[origin]
            if saved is None:
                continue
            if (saved, proof) != (text, evidence):
                db.execute("UPDATE lessons SET text=?,evidence=? WHERE id=?", (text, evidence, number))
            if version == revision and retired == revision % 2 and (retired or replacement is None):
                continue
        else:
            added = db.execute("""INSERT INTO lessons(project,shared,origin,text,basis,evidence)
                SELECT ?,0,?,?,?,? WHERE NOT EXISTS
                (SELECT 1 FROM lessons WHERE project=? AND basis!='collection' AND text=?)""",
                (namespace, origin, text, "feedback" if origin in submitted else "synced",
                 evidence, namespace, text))
            if not added.rowcount:
                continue
            number = added.lastrowid
        set_revision(db, number, revision)


def set_revision(db, number, revision):
    db.execute("""UPDATE lessons SET retired=CASE WHEN ? THEN CURRENT_TIMESTAMP END
                  WHERE id=? AND (retired IS NOT NULL)!=?""", (revision % 2, number, revision % 2))
    db.execute("""INSERT INTO lesson_versions VALUES(?,?) ON CONFLICT(lesson_id)
                  DO UPDATE SET revision=excluded.revision WHERE revision!=excluded.revision""", (number, revision))
    if not revision % 2:
        db.execute("DELETE FROM replacements WHERE original=?", (number,))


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


def history(project):
    page = "history"
    while rows := request(project, page):
        yield from rows
        page = "history?before=" + str(rows[-1]["cursor"])


def export(project, path):
    seen = set()
    with path.open("x", encoding="utf8") as output:
        for row in history(project):
            if row["id"] not in seen:
                rec = show(project, row["id"])
                output.write(engine.encode(dict(version=1, project=project, **rec)) + "\n")
                seen.add(row["id"])
    return dict(reviews=len(seen), path=str(path))


def confirmed_cost(record):
    current = record["rounds"][-1]
    if not current.get("response_id") or not current.get("cache_accounted"):
        raise ValueError("Cannot settle without confirmed usage")
    cost = engine.charge(record["spec"]["model"], current, cache=record["spec"].get("cache", False))
    if not 0 < cost <= current["reserve"] or cost != current.get("cost"):
        raise ValueError("Charge does not match the saved usage and reservation")
    return cost


def settle(project, record):
    current = record["rounds"][-1]
    if current["status"] in ("needs_reconciliation", "incomplete"):
        cost = confirmed_cost(record)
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
