"""Read-only lesson planning for explicit project documents."""
from collections import Counter
from pathlib import Path
import json
import re

from engine import source_path
from review_memory import FIELDS, digest, parse

HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
ANCHOR = re.compile(r'^<a id="([^"]+)"></a>$')
LINK = re.compile(r"\]\(([^()\s#]+\.md)#([^()\s]+)\)", re.I)
SIGNAL = re.compile(r"\b(?:P[0-3]|changes requested|blocker|regression|incorrect|failed|hold)\b", re.I)
FIELD = re.compile(r"^(Finding|Cause|Fix|Check|Expected|Correction|Revision|Category|Component):\s*(.+)$", re.I)
ELIGIBLE = {"confirmed", "corrected"}


def sections(text, group=False):
    title, start, lines, anchors, labels = "", 1, [], [], []
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            if line.strip().startswith(fence):
                fence = None
            continue
        if mark := re.match(r"^\s*(`{3,}|~{3,})", line):
            fence = mark[1]
        elif anchor := ANCHOR.fullmatch(line.strip()):
            anchors.append(anchor[1])
        elif heading := HEADING.match(line):
            if group and title and len(heading[1]) > 2 and not re.match(
                    r"(?:[A-Z][a-z]+ \d{1,2},? 20\d\d|20\d\d-\d\d-\d\d)", heading[2]):
                lines.append(heading[2])
                continue
            if title:
                yield title, start, labels, lines
            title, start, lines = heading[2].strip(), number, []
            labels = anchors + [re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")]
            anchors = []
        elif line.strip():
            lines.append(line.strip())
    if title:
        yield title, start, labels, lines


def journal(text, name, history, skipped, distill=False):
    links = {}
    has_sections = text.startswith("# ") and re.search(r"^##\s+", text, re.M)
    for title, line, _, lines in sections(text, group=history is None):
        links.update(dict.fromkeys(LINK.findall("\n".join(lines))))
        if has_sections and line == 1:
            continue
        body = [s for s in lines if not re.fullmatch(r"\[[^]]+\]\([^)]+\.md#[^)]+\)", s)]
        if body:
            yield draft(name, title, line, body, distill)
    if not links and history is None:
        return
    if history is None:
        raise ValueError("Supply the linked history file explicitly")
    path, content = history
    targets = {}
    for file, anchor in links:
        if (Path(name).parent / file).as_posix() == path:
            targets[anchor] = []
        else:
            skipped.append(file)
    if not targets:
        raise ValueError("History is not linked by this journal")
    for title, line, labels, lines in sections(content):
        for key in set(labels).intersection(targets):
            targets[key].append((title, line, lines))
    for key, matches in targets.items():
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous history anchor: {key}")
        title, line, lines = matches[0]
        yield draft(path, title, line, lines, distill)


LEADS = {
    "cause": re.compile(r"\b(?:because|root cause|caused by|ignores?|erases?|mistakes?|assumes?|fails to)\b", re.I),
    "check": re.compile(r"\b(?:changed only|replaced only|changing only|altered only|control pair|"
                        r"original-backed (?:consumer )?pair|counterexample|matched twin)\b", re.I),
    "outcome": re.compile(r"\b(?:now (?:holds?|refuses?|rejects?|preserves?)|deferred|"
                          r"withholds?|correctly refused|closed on|fixed by|resolved by)\b", re.I),
}
ISSUE = re.compile(r"\b(?:still (?:admits?|accepts?|allows?|reports?|returns?|fails?)|"
                   r"falsely|wrongly|incorrectly|instead qualifies|incorrect|erroneously)\b", re.I)


def draft(source, title, line, lines, distill=False):
    ambiguous = set()
    fields = {}
    for text in lines:
        if match := FIELD.match(text):
            key = match[1].lower()
            if fields.setdefault(key, match[2]) != match[2]:
                ambiguous.add(key)
    if distill and ambiguous:
        fields["ambiguous"] = sorted(ambiguous)
    if "finding" not in fields and title.casefold() not in {"current checkpoint", "table of contents", "index"}:
        fields["finding"] = next((s for s in lines if SIGNAL.search(s)), "")
    fields.setdefault("finding", "")
    if distill and fields["finding"] and not any(s.lower().startswith("finding:") for s in lines):
        sentences = [s for text in lines for s in re.split(r"(?<=[.!?])\s+", text)]
        fields["excerpt"] = next((s for s in sentences if ISSUE.search(s)), fields["finding"])
        fields["leads"] = {}
        for role, pattern in LEADS.items():
            for sentence in sentences:
                if match := pattern.search(sentence):
                    start = max(0, match.start() - 120)
                    fields["leads"][role] = sentence[start:start+320]
                    break
    raw = "\n".join([title, *lines]).encode()
    return dict(source=source, line=line, title=title, status="unresolved",
                id=digest(raw), **fields)


def grouping(row):
    fields = ("component", "category", "finding", "check", "expected", "correction", "status")
    values = tuple(row.get(k, "") for k in fields)
    if row.get("check") and row.get("expected") and row.get("finding"):
        return ("matching_check", *values)
    title = row["title"].casefold()
    title = re.sub(r"^(?:[a-z]+ \d{1,2}(?:,? 20\d\d)?|20\d\d-\d\d-\d\d)\s*", "", title)
    title = re.sub(r"^\d{1,2}:\d\d\s*[ap]\.?m\.?(?: eastern)?\s*", "", title)
    phase = re.match(r"^(.+? phase \d+[a-z]?)\b", title)
    if phase:
        topic = phase[1]
    else:
        words = re.findall(r"\w+", title)
        filler = {"independent", "re", "review", "rereview", "of", "the", "a", "and", "for", "on"}
        topic = " ".join([word for word in words if word not in filler][:4])
        if len(topic.split()) < 3:
            return ("single", row["id"])
    return ("related_topic", topic, *values[:2], *values[3:])


def grouped_preview(groups, offset, limit):
    repeated = [(key, refs) for key, refs in groups.items() if len(refs) > 1]
    repeated.sort(key=lambda pair: -len(pair[1]))
    items = []
    for key, refs in repeated[offset:offset+limit]:
        items.append(dict(basis=key[0], title=key[1][:240] if key[0] == "related_topic" else refs[0]["title"][:240], count=len(refs),
                          offsets=[ref["offset"] for ref in refs],
                          representative=refs[0], last=refs[-1], requires_review=True))
    return dict(total=len(repeated), members=sum(len(refs) for _, refs in repeated),
                singletons=len(groups)-len(repeated), items=items,
                next_offset=offset+limit if offset+limit < len(repeated) else None)


def lesson_page(drafts, offset, limit):
    lessons = {}
    for index, row in drafts:
        ref = {k: row[k] for k in ("id", "source", "line", "revision", "correction") if k in row}
        ref["offset"] = index
        fields = dict(problem=row.get("excerpt", row["finding"]) or row["title"], cause=row.get("cause"),
                      fix=row.get("fix"), check=row.get("check"), expected=row.get("expected"))
        key = (index,)
        if all(fields.values()) and row["finding"] and "excerpt" not in row and not row.get("ambiguous"):
            key = (grouping(row), row["cause"], row["fix"])
        if key not in lessons:
            lessons[key] = dict(title=row["title"][:240], status=row["status"],
                                requires_review=True, references=[],
                                ambiguous=row.get("ambiguous", []), leads=row.get("leads", {}),
                                missing=[k for k, v in fields.items() if not v],
                                **{k: v[:480] if v else None for k, v in fields.items()})
        lessons[key]["references"].append(ref)
    total = len(lessons)
    return dict(total=total, combined=len(drafts)-total,
                items=list(lessons.values())[offset:offset+limit],
                next_offset=offset+limit if offset+limit < total else None)


def preview_rows(root, file, history, distill):
    inputs, skipped = {}, []

    def document(filename, suffixes):
        path = Path(filename)
        if path.anchor or ".." in path.parts or path.suffix.lower() not in suffixes:
            raise ValueError("Select a relative project document")
        name, path = source_path(root, filename)
        if path.suffix.lower() not in suffixes:
            raise ValueError("Unexpected document type")
        raw = path.read_bytes()
        inputs[name] = digest(raw)
        return name, raw.decode("utf-8-sig")

    name, text = document(file, {".md", ".json"})
    if name.lower().endswith(".json"):
        if history:
            raise ValueError("History only applies to journals")
        _, batch = parse(text.encode(), None)
        rows = (dict(source=name, **json.loads(body)) for _, body in batch.values())
    else:
        rows = journal(text, name, document(history, {".md"}) if history else None, skipped, distill)
    return rows, inputs, skipped


def disposition(row, records, seen):
    saved = records.get(row["id"])
    if saved is not None:
        state = "existing" if saved == {k: v for k, v in row.items() if k != "source"} else "conflict"
    elif "line" in row:
        state = "candidate" if row["finding"] or SIGNAL.search(row["title"]) else "unclassified"
    else:
        state = "eligible" if row["status"] in ELIGIBLE else "held"
    key = row["id"] if "line" in row else digest(json.dumps(
        [row[k] for k in FIELDS if k != "id"], ensure_ascii=False).encode())
    if key in seen and state not in ("existing", "conflict"):
        state = "duplicate"
    return state, key


def plan(root, file, history=None, offset=0, limit=10, *, records, distill=False, semantic=False, consolidate=False, usd_per_million=None):
    if sum((semantic, consolidate, distill)) > 1:
        raise ValueError("Choose one preview mode")
    drafts = []
    grouped = semantic or consolidate
    if not 1 <= limit <= 25 or offset < 0:
        raise ValueError("Use a nonnegative offset and a limit from 1 to 25")
    if usd_per_million is not None and not 0 <= usd_per_million <= 1000000:
        raise ValueError("Invalid embedding rate")
    rows, inputs, skipped = preview_rows(root, file, history, distill)
    counts = Counter()
    seen, items, groups = {}, [], {}
    size = 0
    for index, row in enumerate(rows):
        state, key = disposition(row, records, seen)
        if state in ("eligible", "candidate"):
            size += len("\n".join(row.get(k, "") for k in
                                 ("title", "component", "category", "finding", "check")).encode())
            if distill:
                drafts.append((index, row))
            if grouped:
                ref = {k: row[k][:480] if isinstance(row[k], str) else row[k]
                       for k in ("id", "source", "line", "title", "finding", "check", "expected", "correction")
                       if k in row}
                ref["offset"] = index
                groups.setdefault(grouping(row), []).append(ref)
        if not grouped and not distill and offset <= index < offset + limit:
            item = {k: v[:480] if isinstance(v, str) else v for k, v in row.items() if k != "evidence"}
            item["disposition"] = state
            if state == "duplicate":
                item["first_offset"] = seen[key]
            items.append(item)
        seen.setdefault(key, index)
        counts[state] += 1
    total = sum(counts.values())
    if not total:
        raise ValueError("No review sections or cases found")
    if distill:
        page = lesson_page(drafts, offset, limit)
    elif semantic:
        from memory_semantic import pairs
        page = pairs([refs[0] for refs in groups.values() if len(refs) == 1], offset, limit)
    elif consolidate:
        page = grouped_preview(groups, offset, limit)
    else:
        page = dict(total=total, items=items, next_offset=offset+limit if offset+limit < total else None)
    tokens = (size+3)//4
    return dict(version=1, preview_only=True, api_requests=0, inputs=inputs, skipped_links=len(skipped), counts=dict(counts),
                **page,
                embedding_bytes=size, estimated_tokens=tokens,
                estimated_usd=None if usd_per_million is None else tokens * usd_per_million / 1e6)
