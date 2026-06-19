# encoding: utf-8
"""
Example: list tasks in a database that have given statuses.
Shows how to build your own query on top of notion.py — just change the
status values below to match your own Notion.

Usage: python3 examples/tasks.py <keyword|db_id> [status1 status2 ...]
  e.g. python3 examples/tasks.py Projects Todo "In progress"
If no statuses are given, DEFAULT_WANT is used.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from notion import Notion, NotionError, db_title, looks_like_id, read_prop  # noqa: E402

DEFAULT_WANT = ["Todo", "In progress"]  # <- change to your own Notion status values


def _title(page):
    for v in page.get("properties", {}).values():
        if v.get("type") == "title":
            return read_prop(v)
    return ""


def _status(page):
    for v in page.get("properties", {}).values():
        if v.get("type") == "status":
            return read_prop(v) or "-"
    return "-"


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: python3 examples/tasks.py <keyword|db_id> [status ...]")
    target = sys.argv[1].strip()
    wants = sys.argv[2:] or DEFAULT_WANT

    n = Notion()
    if looks_like_id(target):
        db_id, name = target, target
    else:
        db = n.find_database(target)  # keyword -> single database
        db_id, name = db["id"], db_title(db)

    print(name)
    rows = n.query_database(db_id)
    total = 0
    for want in wants:
        names = sorted(_title(p) for p in rows if _status(p) == want)
        print(f"\n== {want} ({len(names)}) ==")
        for nm in names:
            print(f" - {nm}")
        total += len(names)
    print(f"\n{total} total")


if __name__ == "__main__":
    try:
        main()
    except NotionError as e:
        sys.exit(f"Error: {e}")
