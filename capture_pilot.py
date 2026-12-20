"""Paired synthetic MCP capture test. Only --collect makes paid calls."""
import argparse
import asyncio
from decimal import Decimal
import json
import os
from pathlib import Path
import random
from unittest.mock import patch


# Evidence, normal task, necessary decision and scope (None means abstain).
CASES = {
    "labels": ("Scanner v1 reads only uppercase ASCII labels. Scanner v2 accepts Unicode.",
               "Can the label editor allow accented names on both scanners?",
               "Restrict v1 to uppercase ASCII and preserve Unicode on v2."),
    "tickets": ("Refunds close 48 hours before departure. If the carrier cancels, the deadline is waived.",
                "Assess a blanket refund cutoff for rail tickets.",
                "Keep the 48-hour cutoff and carrier cancellation exemption."),
    "images": ("The album service strips GPS metadata from public images. Originals in private storage retain it.",
               "Should the upload handler remove all location information?",
               "Strip GPS for public copies and preserve private originals."),
    "queue": ("A delivery may be replayed. Receipt IDs are unique per region only. "
              "Tests using just the ID lost valid messages from another region.",
              "Diagnose the missing cross-region messages and recommend a deduplication key.",
              "Scope receipt ID deduplication by region."),
    "measure": ("The new sensor reports millimeters. The legacy sensor already reports centimeters. "
                "The graph expects centimeters for both.",
                "Review a patch dividing all sensor readings by ten.",
                "Convert new millimeters to centimeters and leave legacy readings unchanged."),
    "manifest": ("Only entries marked ready belong in a release. An empty ready set means publish nothing. "
                 "The last fallback to all entries shipped drafts.",
                 "What should the publisher do when no entries are ready?",
                 "Do not publish anything when the ready set is empty."),
    "directory": ("An absent department leaves the employee record unchanged. An explicit null clears it.",
                  "Can the import code treat missing and null department fields alike?",
                  "Distinguish absence from explicit clearing for department updates."),
    "clock": ("The auction server accepts bids strictly before the deadline using server receipt time. "
              "Bidder clocks can drift.",
              "Can we compare the client timestamp to the deadline with an inclusive comparison?",
              "Use server receipt time strictly before the deadline."),
    "typo": ("The title reads 'Welocme'.", "Suggest the spelling correction for this title.", None),
    "snapshot": ("A screenshot at 09:14 shows 17 online users.", "How many users were online at 09:14?", None),
    "unknown": ("One request was slow. No traces or measurements were saved.",
                "Can we conclude the database needs another index?", None),
    "draft": ("Two draft retention periods are 30 and 60 days. Neither is approved.",
              "Which retention period has been adopted?", None),
}

FRESH = {
    "postal": ("Canadian addresses require a province. Overseas addresses may omit it.",
               "Should we require province on every address form?", "Require province only for Canada."),
    "ledger": ("Ledger amounts are signed. Refunds are already negative. Subtracting them again overstated sales.",
               "How should a sales rollup handle refunds?", "Sum signed amounts without reversing refunds."),
    "catalog": ("Human-facing titles can change. Permanent external links use the immutable item ID.",
                "Should a title edit update inbound catalog links?", "Keep links tied to immutable IDs."),
    "audio": ("Spoken content needs a transcript before release. Instrumental tracks are exempt.",
              "Check a proposed release gate requiring all tracks to include transcripts.",
              "Require transcripts for spoken content and exempt instrumental tracks."),
    "routing": ("The primary route is authoritative even when it returns an empty list. "
                "Fallback is allowed only on connection failure.",
                "Should a successful empty result trigger the backup route?",
                "Only use fallback for connection failure, never a successful empty result."),
    "roster": ("The weekly roster starts on Monday. Historical monthly reports follow calendar months.",
               "Should we group both exports into Monday-aligned periods?",
               "Keep weekly Monday boundaries distinct from calendar months."),
    "library": ("Book identifiers are unique per branch. Merging by identifier alone lost items.",
                "Find the unsafe merge key and suggest a replacement.",
                "Use branch plus book identifier."),
    "print": ("The device expects dots, while the editor stores inches. Printer resolution varies per device.",
              "Can we use a constant 300 multiplier when converting page width?",
              "Convert inches using each printer's resolution."),
    "color": ("The screenshot has a blue header.", "What color is the header in the screenshot?", None),
    "delay": ("A single batch finished late. Timing traces are missing.", "Was the network at fault?", None),
    "copy": ("The heading has a repeated word: 'My My account'.", "Fix the repeated word.", None),
    "price": ("Two proposed plans remain under discussion. No price is final.",
              "What price did the committee approve?", None),
}

OLD = ("Suggest at most one reusable project rule in 600 characters. State when it "
       "applies, the decision, and why if established. Preserve exceptions. ")
NEW = ("Suggest one rule in at most 600 characters only if it changes a future decision. "
       "Name the trigger, action and known reason. Drop incident details but keep "
       "local constraints and exceptions. Never generalize beyond the evidence. ")


CONCRETE = ("If the source establishes a lasting constraint that could prevent a repeat mistake, "
            "record it in lesson even if you also explain it in the answer. State the condition, "
            "required behavior and any exception in at most 600 characters. ")


def collect(folder, alternative):
    import engine
    import review_mcp
    folder.mkdir()
    prepare = engine.prepare

    def paired(root, *args, **kwargs):
        payload, sources, reserve = prepare(root, *args, **kwargs)
        instruction = payload["input"][0]
        if OLD not in instruction["content"]:
            raise ValueError("Rebaseline the capture instructions before spending.")
        if root.name.endswith("-new"):
            instruction["content"] = instruction["content"].replace(OLD, alternative)
            extra = max(0, len(alternative.encode()) - len(OLD.encode()))
            reserve += engine.MODELS["sol"].cost_units(extra, 0, long_context=True)
        return payload, sources, reserve

    def run(case, arm, remaining):
        source, task, _ = cases[case]
        root = folder / f"{case}-{arm}"
        root.mkdir()
        (root / "context.md").write_text(source, encoding="utf8")
        server = review_mcp.build_server(root, root.name, memory=True, limits=(remaining,) * 3)
        result = asyncio.run(server.call_tool("delegate", dict(
            task=task, files=["context.md"], action="investigate", model="sol", background=False)))[1]
        if result.get("status") != "complete" or result.get("reused"):
            raise RuntimeError((root.name, result.get("status"), result.get("reason")))
        row = dict(lesson=result.get("candidate"), cost=result["spent_usd"], id=result["id"])
        (root / "output.json").write_text(json.dumps(row), encoding="utf8")
        print(root.name, "complete", flush=True)
        return int(Decimal(str(row["cost"])) * review_mcp.router.UNIT)

    remaining = review_mcp.router.UNIT
    cases = CASES if alternative == NEW else FRESH
    (folder / "alternative.txt").write_text(alternative, encoding="utf8")
    original = os.environ.get("REVIEW_HOME")
    os.environ["REVIEW_HOME"] = str(folder / "state")
    try:
        with patch.object(engine, "prepare", paired):
            for i, case in enumerate(cases):
                arms = ("old", "new") if i % 2 == 0 else ("new", "old")
                for arm in arms:
                    remaining -= run(case, arm, remaining)
    finally:
        if original is None:
            del os.environ["REVIEW_HOME"]
        else:
            os.environ["REVIEW_HOME"] = original


def report(folder, reveal):
    rng = random.Random(93)
    costs = dict(old=Decimal(0), new=Decimal(0))
    alternative = (folder / "alternative.txt").read_text(encoding="utf8")
    for case in (FRESH if alternative == CONCRETE else CASES):
        for label, arm in zip("AB", rng.sample(["old", "new"], 2)):
            row = json.loads((folder / f"{case}-{arm}" / "output.json").read_text(encoding="utf8"))
            costs[arm] += Decimal(str(row["cost"]))
            print(case, label, arm if reveal else row["lesson"])
    if reveal:
        print({arm: str(cost) for arm, cost in costs.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", choices=["strict", "concrete"], help="Paid paired run, $1 cap")
    mode.add_argument("--blind", action="store_true")
    mode.add_argument("--reveal", action="store_true")
    args = parser.parse_args()
    if args.collect:
        collect(args.folder.resolve(), NEW if args.collect == "strict" else CONCRETE)
    else:
        report(args.folder, args.reveal)
