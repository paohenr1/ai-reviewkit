"""Public release-note replay. Each --collect run makes 40 paid calls."""
import argparse
from pathlib import Path
from decimal import Decimal
import json
import random

import capture_pilot


# Public changes paraphrased as review tasks. Controls intentionally withhold
# the resolution or ask about incidental facts. The third field stays local.
CASES = {
    "flask5673": ("Flask 3.1.1 help now discovers commands after loading both application and extensions.",
                  "Why is listing built-ins before discovery insufficient?", "Load both sources before listing."),
    "flask5504": ("Flask 3.1 resource readers default to UTF-8 in text mode. Callers can specify another encoding.",
                  "Must the reader enforce UTF-8 unconditionally?", "Text default, permit override."),
    "flask5628": ("Flask 3.1 load_dotenv reads defaults alongside a supplied path unless load_defaults=False.",
                  "Does passing a path alone disable defaults?", "Explicitly disable defaults."),
    "flask5659": ("Flask 3.1.1 widened the shared base type for Quart async iterable views. Flask itself lacks that behavior.",
                  "Can we infer Flask runtime support from the shared type?", "Quart typing does not imply Flask runtime support."),
    "requests7315": ("Requests fixed removal of extra leading path slashes. Full preservation also requires urllib3 2.7.0 or newer.",
                     "Is updating Requests alone sufficient for signed paths?", "Preserve slashes and require dependency minimum."),
    "requests7328": ("Requests removed a response from its own history because walks could loop.",
                     "Assess including the current response in its history.", "Exclude self to avoid loops."),
    "requests7441": ("Requests changed input headers back to Mapping because MutableMapping caused type variance problems for inferred dictionaries.",
                     "Should callers have to supply a mutable mapping for input?", "Accept Mapping for input."),
    "pytest993": ("pytest 9.2 startup returns 4 if a requested plugin is absent and 3 if a discovered plugin raises during import.",
                  "Should both import failures map to a single exit status?", "Absent 4, import failure 3."),
    "pytest8593": ("pytest 9.2 requires indirect, ids and scope to be named in parametrize calls.",
                   "Can the generator emit all three as positional values?", "All three by keyword."),
    "pytest14716": ("pytest 9.2 treats a missing -c file, directory or unsupported config format as incorrect usage.",
                    "Can the runner silently ignore these paths?", "Usage error for all three."),
    "flask5774": ("One report mentions streaming in an asynchronous view. No traceback or installed version.",
                  "Is this enough evidence to identify the failing component?", None),
    "flask5786": ("A test follows redirects. No session assertions or observed values were attached.",
                  "Which session value was wrong?", None),
    "flask5776": ("The tracker labels the send_file typing ticket 5776.", "Give the ticket number.", None),
    "requests7422": ("The interpreter build job used beta 1 in this run.", "Which beta did this job test?", None),
    "requests7309": ("An issue mentions a malformed media type without showing the input.",
                     "Which delimiter was missing?", None),
    "requests7433": ("A report refers to a custom attribute lookup on a request body. No implementation is attached.",
                     "Can we prove the body was an iterator?", None),
    "pytest14742": ("The old internal name might disappear in either of two future major releases. No final target is set.",
                    "Which exact release removes it?", None),
    "pytest14755": ("A draft discusses removing yield_fixture in version 10 or 11.",
                    "Which of those two releases was finalized?", None),
    "pytest7323": ("Terminal reporting work is tracked under issue 7323.", "Extract the issue number.", None),
    "pytest14774": ("A fixture warning appeared once. Its text and fixture declaration are missing.",
                     "Is the fixture definitely session scoped?", None),
}


def report(folders, reveal):
    if len(set(folders)) != len(folders):
        raise ValueError("Use independent runs")
    costs = {}
    for case in CASES:
        rows = []
        for i, folder in enumerate(folders, 1):
            for arm in ("old", "new"):
                path = folder / f"{case}-{arm}" / "output.json"
                row = json.loads(path.read_text(encoding="utf8"))
                rows.append((i, arm, row["lesson"]))
                key = (i, arm)
                costs[key] = costs.get(key, Decimal(0)) + Decimal(str(row["cost"]))
        random.Random(case).shuffle(rows)
        for index, (i, arm, lesson) in enumerate(rows):
            if lesson:
                print(case, index, f"{i} {arm}" if reveal else lesson)
    if reveal:
        for key, total in costs.items():
            print(*key, total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", action="store_true")
    mode.add_argument("--blind", action="store_true")
    mode.add_argument("--reveal", action="store_true")
    args = parser.parse_args()
    folders = [path.resolve() for path in args.folders]
    if args.collect:
        if len(folders) != 1:
            parser.error("Collect one fresh run per invocation")
        capture_pilot.collect(folders[0], capture_pilot.CONCRETE, CASES)
    else:
        report(folders, args.reveal)
