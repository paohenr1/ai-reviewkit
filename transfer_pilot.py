"""Offline storage and retrieval experiment. Only --openai sends synthetic text."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import tempfile

import review


def setup(db):
    # One trusted group for this experiment. Bind approval to the exact text.
    db.executescript("""
        CREATE TEMP TABLE members(project TEXT PRIMARY KEY);
        CREATE TEMP TABLE approved(lesson_id INTEGER PRIMARY KEY, digest TEXT NOT NULL);
    """)


def approve(db, number):
    text, = db.execute("SELECT text FROM lessons WHERE id=?", (number,)).fetchone()
    db.execute("INSERT OR REPLACE INTO approved VALUES(?,?)", (number, review.e.fingerprint(text)))


def pool(db, project):
    local = review.project_lessons(db, project)
    rows = db.execute("""
        SELECT text, digest FROM lessons JOIN approved ON lesson_id=id
        WHERE project IN (SELECT project FROM members)
          AND ? IN (SELECT project FROM members) AND project<>?
          AND domain='engineering' AND basis IN ('feedback','synced') AND retired IS NULL
    """, (project, project))
    return sorted(set(local).union(text for text, digest in rows
                  if text and not review.private_note(text) and review.e.fingerprint(text) == digest))


def seed(db, cases, wording):
    setup(db)
    for case in cases:
        project = case["project"]
        db.execute("INSERT INTO members VALUES(?)", (project,))
        for field in ("local", wording):
            candidate = review.propose(db, project, "engineering", case[field])
            result = review.feedback(db, project, candidate["id"], "verified", "Synthetic observation.")
            if field == wording:
                approve(db, result["lesson"])


class KeywordsOnly:
    def shortlist(self, *args, **kwargs):
        return [], "disabled"


def experiment(cases, wording, folder):
    with closing(review.db_open(folder)) as db:
        seed(db, cases, wording)
        for scope, read in (("project", review.project_lessons), ("pool", pool)):
            for i, case in enumerate(cases):
                target = cases[(i + 1) % len(cases)]["project"]
                for kind, project, expected in (("same", case["project"], case["local"]),
                                                ("transfer", target, case[wording]),
                                                ("negative", target, None)):
                    yield scope, kind, case[kind], read(db, project), expected


def vector_search(texts, encode, cutoff):
    import numpy as np
    matrix = np.asarray(encode(texts), dtype=float)
    index = dict(zip(texts, matrix / np.linalg.norm(matrix, axis=1, keepdims=True), strict=True))

    def select(query, bank):
        scores = sorted(((float(index[t] @ index[query]), t) for t in bank), reverse=True)
        return [text for score, text in scores[:3] if score >= cutoff]

    return select


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openai", action="store_true", help="Bill one small embedding batch")
    args = parser.parse_args()
    from memory_semantic import embeddings
    cases = json.loads(Path(__file__).with_name("examples").joinpath("transfer.json").read_text())
    lessons = sorted({c[k] for c in cases for k in ("local", "incident", "rule")})
    queries = sorted({c[k] for c in cases for k in ("same", "transfer", "negative")})
    texts = lessons + queries
    # Quantized MiniLM scores depend on batch neighbors. Encode each item
    # independently so unrelated queries cannot affect a stored vector.
    methods = {
        "keywords": lambda q, b: review.relevant(q, b, KeywordsOnly()),
        "recall": review.relevant,
        "minilm": vector_search(texts, lambda items: [embeddings([t])[0] for t in items], .45),
    }
    if args.openai:
        from benchmark import vectors
        methods["small"] = vector_search(texts, vectors, .50)
    print("wording scope method same transfer abstained extra_suggestions")
    with tempfile.TemporaryDirectory() as folder:
        for wording in ("incident", "rule"):
            rows = list(experiment(cases, wording, Path(folder) / wording))
            for scope in ("project", "pool"):
                for name, select in methods.items():
                    hits = dict(same=0, transfer=0, negative=0)
                    extra = 0
                    for group, kind, query, bank, expected in rows:
                        if group != scope:
                            continue
                        picks = select(query, bank)
                        hits[kind] += next(iter(picks), None) == expected
                        extra += sum(t != expected for t in picks)
                    print(wording, scope, name, *hits.values(), extra)


if __name__ == "__main__":
    main()
