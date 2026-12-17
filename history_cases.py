"""Read historical sources without modifying the working tree."""
from pathlib import Path
import subprocess


ISSUES = {
    "99c1402": "Unrelated review checks appear when a filename or check text supplies a missing "
               "topic word. Require two distinct title or ID terms in the question itself. "
               "Compound names count once. Preserve named-function matching with supporting "
               "context and allow paths and check text to rank eligible results.",
    "9c05876": "An exact multi-word topic in a review question can pull in an unrelated partial "
               "match, escalating the model. Suppress partial matches supported only by terms "
               "already covered by a complete multi-word title. Keep independently supported "
               "topics and named function matches. Preserve ranking and limits.",
}


def source(revision, name="review_memory.py"):
    return subprocess.check_output(["git", "show", f"{revision}:{name}"],
                                   cwd=Path(__file__).parent).decode("utf8")


def fixtures():
    return {rev: (task, {"review_memory.py": source(rev+"^")}) for rev, task in ISSUES.items()}


def prepare(folder, rev):
    for name in ("test_review.py", "review.py", "engine.py", "cloud.py",
                 "reviewkit_router.py", "examples/cases.json"):
        path = Path(folder, name)
        path.parent.mkdir(exist_ok=True)
        path.write_text(source(rev, name), encoding="utf8", newline="\n")
