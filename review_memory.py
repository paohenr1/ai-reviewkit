"""Local case storage, verified lesson sets and project-scoped guidance."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing


FIELDS = ["id", "title", "category", "component", "revision", "correction", "finding", "check", "expected", "status"]


def commands(sub):
    group = sub.add_parser("memory", help="Manage local cases and project guidance")
    actions = group.add_subparsers(dest="action", required=True)
    enable = actions.add_parser("enable", help="Activate a verified collection on this device")
    enable.add_argument("sha256", nargs="+")
    enable.add_argument("--semantic", action="store_true", help="Use offline MiniLM for unmatched tasks")
    enable.add_argument("--file", type=Path, help="Collection for a local project")
    actions.add_parser("status")
    curate_command = actions.add_parser("curate", help="Preview reviewed lessons from JSON on stdin")
    curate_command.add_argument("--confirm")
    actions.add_parser("disable")
    actions.add_parser("list", help="List verified D1 lesson sets for a shared project")
    ingest = actions.add_parser("import", help="Preview a case file, or confirm its exact SHA-256")
    ingest.add_argument("file", type=Path)
    ingest.add_argument("--confirm")
    actions.add_parser("search").add_argument("terms", nargs="*", default=[])
    actions.add_parser("inspect").add_argument("case_id")
    plan = actions.add_parser("preview", help="Inspect a journal or case collection without writing")
    plan.add_argument("file")
    plan.add_argument("--history")
    plan.add_argument("--distill", action="store_true")
    plan.add_argument("--semantic", action="store_true")
    plan.add_argument("--consolidate", action="store_true")
    plan.add_argument("--offset", type=int, default=0)
    plan.add_argument("--limit", type=int, default=10)
    plan.add_argument("--usd-per-million", type=float)
    actions.add_parser("verify")
    actions.add_parser("export", help="Print a portable JSON collection")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def validate(case):
    if not isinstance(case, dict) or case.keys() != set(FIELDS) | {"evidence"}:
        raise ValueError("Invalid case fields")
    for key in FIELDS:
        if not isinstance(case[key], str) or not case[key].strip():
            raise ValueError("Missing text for " + key)
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", case["id"]):
        raise ValueError("Use lowercase letters, numbers and hyphens for case IDs")
    if case["status"] not in ("confirmed", "corrected", "rejected", "unresolved", "superseded"):
        raise ValueError("Unknown case status")
    items = case["evidence"]
    if not isinstance(items, list) or not items:
        raise ValueError("Evidence required for " + case["id"])
    labels = set()
    for item in items:
        if (not isinstance(item, dict) or item.keys() != {"label", "text", "sha256"}
                or not all(isinstance(v, str) and v.strip() for v in item.values())
                or item["label"] in labels or digest(item["text"].encode()) != item["sha256"]):
            raise ValueError("Invalid or conflicting evidence for " + case["id"])
        labels.add(item["label"])
    return json.dumps(case, sort_keys=True, separators=(",", ":")).encode()


def preview(path, confirmation):
    return parse(path.read_bytes(), confirmation)


def parse(data, confirmation):
    pin = digest(data)
    if confirmation is not None and confirmation != pin:
        raise ValueError("Confirmation mismatch. Preview the current file again.")
    pack = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    if (not isinstance(pack, dict) or pack.keys() != {"version", "cases"}
            or type(pack["version"]) is not int or pack["version"] != 1
            or not isinstance(pack["cases"], list) or not pack["cases"]):
        raise ValueError("Expected a nonempty version 1 collection")
    batch = {}
    for case in pack["cases"]:
        body = validate(case)
        key = case["id"]
        if key in batch:
            raise ValueError("Duplicate case " + key)
        batch[key] = (digest(body), body)
    return pin, batch


def summary(case):
    return {k: case[k] for k in ("id", "title", "category", "component", "status")}


def lesson_set(data, pin):
    if digest(data) != pin:
        raise ValueError("Lesson set digest mismatch")
    pack = json.loads(data, object_pairs_hook=unique_keys)
    if (not isinstance(pack, dict) or pack.keys() != {"version", "source", "cases"}
            or pack["version"] != 2 or not re.fullmatch("[a-f0-9]{64}", pack["source"])
            or not isinstance(pack["cases"], list) or not pack["cases"]):
        raise ValueError("Expected a verified lesson set")
    batch = {}
    for row in pack["cases"]:
        if (not isinstance(row, dict) or row.keys() != set(FIELDS) or
                any(not isinstance(v, str) or not v.strip() or len(v)>1200 for v in row.values())
                or row["status"] not in ("confirmed", "corrected") or row["id"] in batch):
            raise ValueError("Invalid or duplicate verified lesson")
        body = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
        batch[row["id"]] = (digest(body), body)
    return batch


def curate(root, lessons, confirm=None):
    from engine import source_path
    if not isinstance(lessons, list) or not lessons:
        raise ValueError("Supply a nonempty list of lessons")
    project = str(root.resolve(strict=True))
    documents, cases, batch = {}, {}, {}
    required = {"id", "title", "component", "category", "problem", "cause", "fix", "check", "expected", "sources"}
    for lesson in lessons:
        if not isinstance(lesson, dict) or set(lesson) != required or any(
                not isinstance(lesson[k], str) or not lesson[k].strip() for k in required - {"sources"}):
            raise ValueError("Incomplete lesson")
        if not isinstance(lesson["sources"], list) or not lesson["sources"]:
            raise ValueError("At least one source required")
        evidence = []
        for ref in lesson["sources"]:
            if not isinstance(ref, dict) or set(ref) != {"file", "line", "quote"}:
                raise ValueError("Expected file, line and quote")
            file, line, quote = ref["file"], ref["line"], ref["quote"]
            if (not isinstance(file, str) or Path(file).anchor or ".." in Path(file).parts
                    or type(line) is not int or line < 1 or not isinstance(quote, str)
                    or not 20 <= len(quote.strip()) <= 600):
                raise ValueError("Invalid source reference")
            if file not in documents:
                name, path = source_path(root, file)
                if path.suffix.lower() != ".md":
                    raise ValueError("Select project Markdown")
                documents[file] = name, path.read_text(encoding="utf-8-sig").splitlines()
            name, lines = documents[file]
            if line > len(lines) or quote not in lines[line-1]:
                raise ValueError(f"Quote mismatch at {name} line {line}")
            evidence.append(dict(label=f"{name}#L{line}", text=quote, sha256=digest(quote.encode())))
        evidence.sort(key=lambda e: e["label"])
        key = "lesson-" + lesson["id"]
        if key in cases:
            raise ValueError("Duplicate lesson ID")
        case = {k: lesson[k] for k in ("title", "component", "category", "check", "expected")}
        case.update(id=key, finding=lesson["problem"] + "\nCause: " + lesson["cause"],
                    revision=digest(json.dumps(evidence, sort_keys=True).encode()),
                    correction=lesson["fix"], status="confirmed", evidence=evidence)
        body = validate(case)
        batch[key] = digest(body), body
        cases[key] = case

    stored = local_cases(project)
    prior = {k: digest(validate(stored[k])) if k in stored else None for k in batch}
    changes = {k: "unchanged" if prior[k] == v[0] else "replace" if prior[k] else "add"
               for k, v in batch.items()}
    pin = digest(json.dumps([project, prior, {k: v[0] for k, v in batch.items()}], sort_keys=True).encode())
    if confirm is None:
        return dict(preview_only=True, sha256=pin, changes=changes,
                    lessons=[dict(c, status="unresolved") for c in cases.values()])
    if not confirm or confirm != pin:
        raise ValueError("Preview changed. Check the current sources and stored lessons.")
    if any(change != "unchanged" for change in changes.values()):
        local_cases(project, batch, True, prior=prior)
    return dict(preview_only=False, changes=changes, sha256=pin)


def run(args):
    if args.cloud is not None or args.mcp_project is not None:
        raise ValueError("Memory uses a local --project directory only")
    project = str(args.project.resolve(strict=True))
    if not Path(project).is_dir():
        raise ValueError("Project must be a directory")
    if args.action == "curate":
        import sys
        return curate(Path(project), json.load(sys.stdin.buffer, object_pairs_hook=unique_keys), args.confirm)
    batch = {}
    if args.action == "import":
        pin, batch = preview(args.file, args.confirm)
    write = bool(batch and args.confirm)
    records = local_cases(project, batch, write)
    return result(args, project, records, batch, write, pin if batch else None)


def local_cases(project, batch=None, write=False, *, prior=None):
    batch = batch or {}
    home = Path(os.environ.get("INFERTRIM_HOME", Path.home() / ".infertrim"))
    path = home / "memory.sqlite3"
    if write:
        home.mkdir(parents=True, exist_ok=True)
    records = {}
    if write or path.exists():
        target = path if write else path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(target, uri=True)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS cases(
                    project TEXT, id TEXT, sha256 TEXT NOT NULL, body BLOB NOT NULL,
                    PRIMARY KEY(project,id))""")
            for key, saved, body in db.execute(
                    "SELECT id,sha256,body FROM cases WHERE project=? ORDER BY id", (project,)):
                if not isinstance(body, bytes) or digest(body) != saved:
                    raise ValueError("Stored case damaged: " + key)
                case = json.loads(body, object_pairs_hook=unique_keys)
                if validate(case) != body or case["id"] != key:
                    raise ValueError("Invalid stored case: " + key)
                if prior is None and key in batch and batch[key][1] != body:
                    raise ValueError("Different content for " + key + ". Use a new case ID.")
                records[key] = case
            if write:
                if prior is not None:
                    for k in batch:
                        current = digest(validate(records[k])) if k in records else None
                        if current != prior[k]:
                            raise ValueError("Stored lesson changed. Preview again.")
                db.executemany("""INSERT INTO cases VALUES(?,?,?,?)
                    ON CONFLICT(project,id) DO UPDATE SET sha256=excluded.sha256,body=excluded.body""",
                    ((project, k, *v) for k, v in batch.items() if k not in records or prior is not None and prior[k] != v[0]))
    return records


def result(args, project, records, batch, write, pin):
    if batch:
        new = len(batch.keys() - records.keys())
        if write:
            return dict(sha256=pin, added=new, unchanged=len(batch)-new)
        return dict(project=project, sha256=pin, new=new,
                    cases=[summary(json.loads(body)) for _, body in batch.values()])
    if args.action == "preview":
        from memory_preview import plan
        return plan(Path(project), args.file, args.history, args.offset, args.limit,
                    records=records, distill=args.distill, semantic=args.semantic, consolidate=args.consolidate, usd_per_million=args.usd_per_million)
    if args.action == "verify":
        return dict(verified=len(records), evidence=sum(len(c["evidence"]) for c in records.values()))
    if args.action == "inspect":
        if args.case_id not in records:
            raise ValueError("Unknown case in this project")
        return records[args.case_id]
    if args.action == "export":
        return dict(version=1, cases=list(records.values()))
    terms = ' '.join(args.terms).split()
    results = []
    for case in records.values():
        text = " ".join(case[k] for k in FIELDS).casefold()
        if all(t.casefold() in text for t in terms):
            results.append(dict(summary(case), check=case["check"]))
    return results


def index_collection(db, project, pin, cases):
    """Store text once. The collection holds only search data and local lesson references."""
    index = []
    vectors = {entry["number"]: entry["vector"] for entry in guidance(db, project)[1]
               if "vector" in entry} if cases and "source" in cases[0] else {}
    for case in cases:
        origin = f"collection:{case.get('archive', pin)}:{case['id']}"
        row = db.execute("SELECT id,basis,text FROM lessons WHERE project=? AND origin=?",
                         (project, origin)).fetchone()
        if not row and "source" in case:
            legacy = f"collection:{case['source']}:{case['id']}"
            row = db.execute("SELECT id,basis,text FROM lessons WHERE project=? AND origin=?",
                             (project, legacy)).fetchone()
            if row:
                db.execute("UPDATE lessons SET origin=? WHERE id=?", (origin, row[0]))
        if row:
            number, basis, text = row
            if basis == "deleted":
                continue
            if text != case["check"]:
                raise ValueError("Collection text changed under the same digest")
        else:
            number = db.execute("""INSERT INTO lessons(project,domain,shared,origin,text,basis,evidence)
                VALUES(?,'project',0,?,?,'collection',?)""",
                (project, origin, case["check"], case["title"])).lastrowid
        entry = dict(case, number=number)
        entry["text_digest"] = digest(entry.pop("check").encode())
        index.append(entry)
    if index and all(entry["number"] in vectors for entry in index):
        for entry in index:
            entry.setdefault("vector", vectors[entry["number"]])
    save_index(db, project, pin, index)


def save_index(db, project, pin, index):
    body = json.dumps(index, sort_keys=True)
    db.execute("""INSERT INTO guidance VALUES(?,?,?,?)
                  ON CONFLICT(project) DO UPDATE SET pin=excluded.pin,
                  body=excluded.body, checksum=excluded.checksum""",
               (project, pin, body, digest((pin + body).encode())))


def change_lesson(db, project, args):
    guidance(db, project)
    key = (project, args.number)
    row = db.execute("SELECT domain,text,basis,retired FROM project_lessons WHERE project=? AND id=?", key).fetchone()
    if not row:
        raise ValueError("Unknown lesson in this project")
    domain, text, basis, retired = row
    changing_status = (retired and args.cmd == "restore") or (not retired and args.cmd in ("retire", "supersede"))
    if args.cmd == "supersede" and (retired or args.number == args.replacement or not db.execute(
                "SELECT 1 FROM project_lessons WHERE project=? AND id=? AND domain=? AND retired IS NULL",
                (project, args.replacement, domain)).fetchone()):
        raise ValueError("Choose two distinct active lessons in this project and domain")
    if changing_status and project.startswith("cloud:"):
        import cloud
        cloud.change_status(db, project, args.number, args.cmd != "restore")
    if args.cmd == "restore":
        db.execute("UPDATE lessons SET retired=NULL WHERE project=? AND id=?", key)
        db.execute("DELETE FROM replacements WHERE original=?", (args.number,))
        return {"restored": args.number}
    if args.cmd == "forget":
        if not retired or args.confirm != text:
            raise ValueError("Retire first and confirm the exact lesson text")
        if basis == "collection":
            pin, body = db.execute("SELECT pin,body FROM guidance WHERE project=?", (project,)).fetchone()
            save_index(db, project, pin, [c for c in json.loads(body) if c["number"] != args.number])
        if basis == "reviewed_note":
            import engine
            db.execute("UPDATE lessons SET origin=origin||':'||? WHERE id=?", (engine.fingerprint(text), args.number))
        # Keep the source identity so refreshing a collection cannot revive a forgotten lesson.
        db.execute("UPDATE lessons SET basis='deleted',text=NULL,evidence=NULL WHERE project=? AND id=?", key)
        db.execute("DELETE FROM recall_results WHERE project=? AND lesson_id=?", key)
        db.execute("DELETE FROM memory_events WHERE project=? AND lesson_id=?", key)
        db.execute("DELETE FROM replacements WHERE original=? OR replacement=?", (args.number, args.number))
        return {"forgotten_locally": args.number}
    if args.cmd == "supersede":
        db.execute("INSERT INTO replacements VALUES(?,?)", (args.number, args.replacement))
    db.execute("UPDATE lessons SET retired=coalesce(retired,CURRENT_TIMESTAMP) WHERE project=? AND id=?", key)
    return {"retired": args.number}


def load_collection(pins, shared, file=None, semantic=False):
    if not all(re.fullmatch("[a-f0-9]{64}", key) for key in pins):
        raise ValueError("Expected a collection SHA-256")
    if shared and file:
        raise ValueError("Use the project's verified D1 lesson set without --file")
    if not shared and (not file or len(pins) != 1):
        raise ValueError("Supply one digest and --file for a local collection")
    batch, origins, sources = {}, {}, {}
    for key in pins:
        if shared:
            import cloud
            data = cloud.request(shared, "memory/" + key)["content"].encode()
            entries = lesson_set(data, key)
            sources[key] = json.loads(data)["source"]
        else:
            _, entries = parse(file.read_bytes(), key)
        for name, entry in entries.items():
            if name in batch and batch[name] != entry:
                raise ValueError("Conflicting case ID: " + name)
            batch[name] = entry
            origins.setdefault(name, key)
    pin = pins[0] if len(pins) == 1 else digest(json.dumps(pins).encode())
    cases, texts = [], []
    for _, raw in batch.values():
        case = json.loads(raw)
        if case["status"] in ("confirmed", "corrected"):
            item = {k: case[k] for k in ("id", "title", "category", "component", "check")}
            item["archive"] = origins[case["id"]]
            if shared:
                item["source"] = sources[item["archive"]]
            item["keywords"] = sorted(terms(case["finding"] + " " + case["expected"]))
            cases.append(item)
            if semantic:
                texts.append(" ".join(case[k] for k in ("title", "finding", "check", "expected")))
    if texts:
        from memory_semantic import encode_cases
        for item, vector in zip(cases, encode_cases(texts), strict=True):
            item["vector"] = vector
    return pin, cases


def activation(db, project, args):
    if args.action == "list":
        if not args.cloud:
            raise ValueError("Use --cloud PROJECT to list D1 lesson sets")
        import cloud
        return cloud.request(args.cloud, "memory")
    if args.action == "disable":
        if args.cloud:
            import cloud
            cloud.record(args.cloud, "collections", [], cloud.decisions(cloud.notes(args.cloud)))
        with db:
            db.execute("DELETE FROM guidance WHERE project=?", (project,))
    if args.action == "enable":
        pins = sorted(set(args.sha256))
        pin, cases = load_collection(pins, args.cloud, args.file, args.semantic)
        if args.cloud:
            import cloud
            cloud.record(args.cloud, "collections", pins, cloud.decisions(cloud.notes(args.cloud)))
        db.execute("BEGIN IMMEDIATE")
        with db:
            index_collection(db, project, pin, cases)
    pin, cases, pins = guidance(db, project)
    return dict(project=project, enabled=bool(pin), sha256=pin, eligible=len(cases),
                collections=pins, semantic=bool(cases and "vector" in cases[0]))


def migrate_inline(db):
    # Re-read inside the lock so concurrent startup cannot import twice.
    legacy = """SELECT project,pin,body,checksum FROM guidance
                WHERE instr(body,'"check":') AND json_valid(body) AND json_type(body,'$[0].check')='text'"""
    if db.execute(legacy).fetchone():
        db.execute("BEGIN IMMEDIATE")
        with db:
            for project, pin, body, checksum in db.execute(legacy).fetchall():
                if digest((pin + body).encode()) == checksum:
                    index_collection(db, project, pin, json.loads(body))


def guidance(db, project):
    row = db.execute("SELECT pin,body,checksum FROM guidance WHERE project=?", (project,)).fetchone()
    if not row:
        return None, [], []
    pin, body, checksum = row
    if digest((pin + body).encode()) != checksum:
        raise ValueError("Damaged review memory. Enable the verified collection again.")
    index = json.loads(body)
    rows = {num: (text, retired) for num, text, retired in db.execute(
        "SELECT id,text,retired FROM lessons WHERE project=? AND basis='collection'", (project,))}
    cases = []
    for item in index:
        text, retired = rows.get(item["number"], (None, None))
        if text is None or digest(text.encode()) != item["text_digest"]:
            raise ValueError("Damaged collection lesson")
        if retired is None:
            cases.append(dict(item, check=text))
    return pin, cases, sorted({c.get("archive", pin) for c in index})


def terms(text):
    return topic_terms(re.sub(r"([a-z])([A-Z])", r"\1 \2", text))


def topic_terms(text):
    words = re.findall(r"[a-z]{3,}", text.lower())
    return set(words).difference(["and", "are", "check", "does", "file", "for", "from", "how", "into", "its", "review", "that", "the", "this", "with"])


def select(db, project, spec):
    if spec.get("blind") or spec.get("learning") is False:
        return None, {}
    pin, cases, _ = guidance(db, project)
    if not cases:
        return None, {}
    topic = topic_terms(spec["task"])
    task = terms(spec["task"])
    paths = terms(" ".join(spec["files"]))
    identifiers = terms(" ".join(re.findall(r"\w+_\w+", spec["task"])))
    titles = {c["id"]: topic_terms(c["title"]) for c in cases}
    complete = [words for words in titles.values() if len(words) >= 2 and words <= topic]
    ranked = []
    for c in cases:
        words = titles[c["id"]]
        title = words | topic_terms(c["id"])
        matched = topic & title
        keywords = set(c["keywords"])
        named = identifiers & keywords
        specific = named and ((task & keywords) - named)
        if not specific:
            if len(matched) < 2:
                continue
            if words - topic and any(matched <= full for full in complete):
                continue
        subject = title | terms(c["component"] + " " + c["check"])
        score = 3 * len(matched) + 2 * len(named) + len(task & subject) + len(paths & subject)
        ranked.append((-score, c["id"], c))
    semantic = not ranked and "vector" in cases[0]
    if semantic:
        from memory_semantic import scores
        try:
            similarity = scores(spec["task"], [c["vector"] for c in cases])
        except (ImportError, OSError, ValueError):
            if "role" in spec:
                raise
            return None, {}
        order = sorted(range(len(cases)), key=similarity.__getitem__, reverse=True)
        best = order[0]
        if similarity[best] >= 0.55 and (len(order) == 1 or similarity[best] - similarity[order[1]] >= 0.08):
            case = cases[best]
            ranked.append((-similarity[best], case["id"], case))
    checks = {}
    ids = []
    categories = []
    origins = set()
    for _, key, case in sorted(ranked):
        check = case["check"]
        if check in checks or len(json.dumps([*checks, check]).encode()) > 1200:
            continue
        checks[check] = case["number"]
        ids.append(key)
        categories.append(case["category"])
        origins.add(case.get("archive", pin))
        if len(ids) == 3:
            break
    if not checks:
        return None, {}
    match = dict(sha256=next(iter(origins)) if len(origins) == 1 else pin, ids=ids, categories=categories)
    if semantic:
        match["method"] = "semantic"
    return match, checks
