"""Render private InferTrim activity and refresh unedited vault notes."""
import json
import re
import uuid

import engine as e


def plain(value):
    return "".join(c if c.isalnum() or c in " .,:;()-_/'" else f"&#{ord(c)};" for c in " ".join((value or "").split()))


def catalog_markdown(catalog, wording, lines, stamp):
    groups = {}
    for item in catalog:
        groups.setdefault(item["status"], []).append(item)
    lines.extend([f"{len(catalog)} checks · {stamp}", ""])
    refs = ["> [!info]- Sources and original wording"]
    for state, items in sorted(groups.items()):
        label = plain(state.capitalize())
        lines.extend([f"## {label} ({len(items)})", ""])
        for n, item in enumerate(sorted(items, key=lambda x: x["title"].casefold()), 1):
            text = item["text"]
            name = plain(item["title"])
            lines.extend([f"{n}. **{name}**  ", f"    {plain(wording.get(text, text))}", ""])
            refs.append(f"> - **{label} {n}** · {name} · {plain(item['origin'])}")
            if text in wording:
                refs.append(f">   - {plain(text)}")
    return "\n".join(lines + refs)


def lesson_markdown(item, index, wording):
    text = item["text"]
    check = item["kind"] == "check"
    lines = []
    ratings = ", ".join(f"{n} {k}" for k, n in item.get("ratings", {}).items())
    if item["basis"] == "bank":
        lines.extend(["", f"{index}. {plain(wording.get(text, text))}"])
        if ratings:
            lines.append("    " + ratings)
        return lines
    name = f"{plain(item['component'])} · {plain(item['title'])} · " if check else ""
    lines.extend(["", f"**{name}Lesson {item['number']}**", "", plain(wording.get(text, text)), "",
                  "> [!example]- Source" if check else "> [!example]- Evidence and source"])
    if text in wording:
        lines.extend([f"> **Original wording** · {plain(text)}", ">"])
    if ratings:
        lines.append("> Recall feedback · " + ratings)
    if not check:
        lines.extend([f"> {plain(item['evidence'])}", ">"])
    lines.extend([f"> {item['created']} UTC · {plain(item['basis'])} · {plain(item['origin'])}",
                  f"> Included in {item['inclusions']} completed requests in the last seven days."])
    return lines


def append_inactive(lines, report):
    for key, label in (("pending", "Unverified candidates"), ("retired", "Retired lessons")):
        if report[key]:
            lines.extend(["", f"## {label} ({len(report[key])})", ""])
        for item in report[key]:
            if key == "pending":
                state = f"expires {item['expires']} UTC" if item["expires"] else "waiting for D1"
                lines.append(f"- {plain(item['text'])} ({state})")
            else:
                successor = f" → lesson {item['replacement']}" if item["replacement"] else ""
                lines.append(f"- Lesson {item['number']}{successor} · {plain(item['text'])}")


def activity_markdown(report, wording=None):
    wording = wording or {}
    project = report["project"].removeprefix("cloud:").removeprefix("mcp:")
    title = " ".join(w.capitalize() for w in project.split("-"))
    lines = [f"# {plain(title)}", ""]
    stamp = f"Updated {report['as_of_utc']} UTC"
    if "catalog" in report:
        return catalog_markdown(report["catalog"], wording, lines, stamp)

    lines.extend([stamp, ""])
    groups = {"guidance": [], "check": []}
    for item in report["active"]:
        groups[item["kind"]].append(item)
    for kind, items in groups.items():
        check = kind == "check"
        label = "Regression checks" if check else "Project guidance"
        if not check and any("bank_number" in item for item in items):
            label = "Shared guidance"
        lines.append(f"## {label} ({len(items)})")
        for index, item in enumerate(items, 1):
            lines.extend(lesson_markdown(item, index, wording))
        lines.append("")
    append_inactive(lines, report)
    lines.extend(["", "> [!info]- Activity over the last seven days", ">",
                  "> | Activity | Count |", "> | --- | ---: |"])
    for role, count in report.get("completed_by_role", {}).items():
        lines.append(f"> | Completed {plain(role)} | {count} |")
    for key, value in report["week"].items():
        lines.append(f"> | {key.replace('_', ' ').capitalize()} | {value} |")
    lines.extend([">", "> " + report["note"]])
    return "\n".join(lines)


def write_snapshot(report, vault):
    vault.mkdir(parents=True, exist_ok=True)
    if "bank" in report:
        project = "shared-bank"
        target = vault / "InferTrim Lessons.md"
    else:
        project = report["project"]
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", project).strip("-")[:64]
        kind = "catalog" if "catalog" in report else "memory"
        target = vault / f"InferTrim-{slug}-{kind}.md"
    prefix = f"<!-- InferTrim {e.fingerprint(project)} "
    saved = None
    if target.exists():
        previous = target.read_text(encoding="utf8")
        if previous.startswith(prefix):
            marker, _, saved = previous.partition("\n")
        else:
            saved, _, marker = previous.removesuffix("\n").rpartition("\n")
        if marker != prefix + e.fingerprint(saved) + " -->":
            raise ValueError("Snapshot was edited. Move the existing note before refreshing.")
    edits = vault / ".infertrim-wording.json"
    wording = json.loads(edits.read_text(encoding="utf8")) if edits.exists() else {}
    if not isinstance(wording, dict) or not all(isinstance(v, str) and v.strip() for v in wording.values()):
        raise ValueError("Expected a mapping of original text to display text")
    if "bank" in report:
        items = [f"{i}. {plain(wording.get(text, text))}" for i, text in enumerate(report["bank"], 1)]
        body = f"# Verified lessons ({len(items)})\n\n" + "\n\n".join(items) + "\n"
    else:
        body = activity_markdown(report, wording) + "\n"
    if saved == body:
        return str(target)
    temporary = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(body + "\n" + prefix + e.fingerprint(body) + " -->\n", encoding="utf8", newline="\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target)
