"""Independent tickets against the same small order reporting service."""

SERVICE = {
    "orders.py": '''"""Public API. Events can arrive out of order, be retried or be corrected.

An event is a dict with shop, id, revision, day (ISO date), sku, units,
and optional void. Identity is (shop, id). The highest revision replaces
the entire event, including its day. Equal revisions are identical.
Void events retract earlier facts. Negative units represent returns.
"""
from journal import Journal
from dashboard import Dashboard
from exports import export


class Service:
    def __init__(self):
        self.journal = Journal()
        self.dashboard = Dashboard(self.journal)

    def ingest(self, events):
        for event in events:
            self.journal.append(event)

    def report(self, shop, start, end, sku=None):
        """Fresh caller-owned list of daily rows for the inclusive date range."""
        return self.dashboard.report(shop, start, end, sku)

    def export(self, shop, start, end, sku=None):
        return export(self.journal, shop, start, end, sku)

    def audit(self, shop):
        """Every delivery for the shop, including retries, in arrival order."""
        return [dict(row) for row in self.journal.rows if row["shop"] == shop]
''',
    "journal.py": '''class Journal:
    def __init__(self):
        self.rows = []

    def append(self, event):
        self.rows.append(dict(event))

    def scan(self, shop, start, end, sku=None):
        for row in self.rows:
            if row["shop"] != shop or row.get("void"):
                continue
            if sku is not None and row["sku"] != sku:
                continue
            if start <= row["day"] <= end:
                yield row
''',
    "calendar_days.py": '''from datetime import date, timedelta


def days(start, end):
    current = date.fromisoformat(start)
    stop = date.fromisoformat(end)
    while current <= stop:
        yield current.isoformat()
        current += timedelta(days=1)
''',
    "metrics.py": '''"""Both channels publish net units and trailing seven calendar day net units.

Include the row date and six preceding days, even before the requested
display window. Emit every requested day, including days without sales.
"""
from calendar_days import days


def daily(events, start, end):
    counts = {}
    for event in events:
        day = event["day"]
        counts[day] = counts.get(day, 0) + event["units"]
    result = []
    for day in days(start, end):
        units = counts.get(day, 0)
        week = sum(row["units"] for row in result[-6:]) + units
        result.append({"day": day, "units": units, "week": week})
    return result
''',
    "dashboard.py": '''from metrics import daily


class Dashboard:
    """Reuse computed reports for repeated identical reads.

    Writes invalidate reports only for the affected shop. No journal
    scans on cache hits. Keep at most one result per query.
    """
    def __init__(self, journal):
        self.journal = journal
        self.cache = {}

    def report(self, shop, start, end, sku=None):
        key = (shop, start, end)
        if key not in self.cache:
            events = self.journal.scan(shop, start, end, sku)
            self.cache[key] = daily(events, start, end)
        return self.cache[key]
''',
    "exports.py": '''from metrics import daily
from rendering import csv_rows


def export(journal, shop, start, end, sku=None):
    events = journal.scan(shop, start, end, sku)
    return csv_rows(daily(events, start, end))
''',
    "rendering.py": '''def csv_rows(rows):
    lines = ["day,units,week"]
    for row in rows:
        lines.append("{day},{units},{week}".format(**row))
    return "\\n".join(lines) + "\\n"
''',
}

TICKETS = {
    name: (issue + " Fix this issue only. Preserve the public API and documented behavior.", SERVICE)
    for name, issue in (
        ("revisions", "Support sees duplicate sales and retracted sales on freshly generated reports "
         "and exports after replaying an order feed. The audit log is correct and must stay intact."),
        ("window", "Merchants say the weekly number changes when they narrow the date range. "
         "We reproduced it on both the dashboard and the downloaded CSV, even with a fresh service."),
        ("stale", "After importing new sales the dashboard sometimes shows old figures. Switching "
         "product filters or editing a returned row also seems to affect later reports. Keep caching."),
    )
}
