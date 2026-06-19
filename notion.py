# encoding: utf-8
"""
Minimal Notion REST client (standard library only, zero dependencies).
Talks to the official Notion API directly, not the claude.ai connector
(which is slow and silently drops results).

Set the token:
  python3 notion.py setup                  # interactive paste (hidden input, auto-cleaned + verified)
  or set env NOTION_TOKEN, or put NOTION_TOKEN=... in ~/.claude/.env or ./.env

Quick CLI:
  python3 notion.py search KEYWORD          # search pages / databases
  python3 notion.py search KEYWORD database # databases only
  python3 notion.py query <db_id>           # dump every row's properties

As a library:
  from notion import Notion, prop, read_props
  n = Notion()
  db = n.find_database("Projects")          # keyword -> single database
  rows = n.query_database(db["id"])         # auto-paginated
  for r in rows: print(read_props(r))       # properties -> clean dict
  n.create_page(db["id"], {"Name": prop.title("Hi"),
                           "Status": prop.status("Todo")})

Prerequisite: share the target page / database with your integration in
Notion, otherwise the API cannot see it.
"""
import json
import os
import re
import sys
import urllib.request
import urllib.error

NOTION_VERSION = "2022-06-28"
BASE = "https://api.notion.com/v1"
HOME_ENV = os.path.expanduser("~/.claude/.env")


# -- token / shared helpers -----------------------------------------

def _read_env_key(path, key):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(rf"\s*{key}\s*=\s*(.+)", line)
                if m:
                    return m.group(1).strip().strip("\"'").strip()
    except OSError:
        pass
    return None


def load_token():
    """env NOTION_TOKEN -> ~/.claude/.env -> ./.env. Never printed."""
    if os.environ.get("NOTION_TOKEN"):
        return os.environ["NOTION_TOKEN"].strip()
    for p in (HOME_ENV, os.path.join(os.getcwd(), ".env")):
        v = _read_env_key(p, "NOTION_TOKEN")
        if v:
            return v
    raise NotionError("no_token", "NOTION_TOKEN not found (set env or run: notion.py setup)")


def looks_like_id(s):
    """Notion id: 32 hex chars, or a dashed UUID."""
    return bool(re.fullmatch(r"[0-9a-fA-F]{32}", s) or
                re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                             r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", s))


def db_title(db):
    return "".join(x.get("plain_text", "") for x in db.get("title", []))


def page_title(page):
    for p in page.get("properties", {}).values():
        if p.get("type") == "title":
            return read_prop(p)
    return ""


class NotionError(Exception):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code


# -- client ---------------------------------------------------------

class Notion:
    def __init__(self, token=None, version=NOTION_VERSION):
        self.token = (token or load_token()).strip()
        self.version = version

    def _request(self, method, path, body=None):
        url = path if path.startswith("http") else f"{BASE}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": self.version,
            "Content-Type": "application/json",
        })
        try:
            with urllib.request.urlopen(req) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            err = json.load(e)
            raise NotionError(err.get("code"), err.get("message")) from None

    def _paginate(self, path, body):
        results, body, cursor = [], dict(body or {}), None
        while True:
            if cursor:
                body["start_cursor"] = cursor
            d = self._request("POST", path, body)
            results += d.get("results", [])
            if not d.get("has_more"):
                return results
            cursor = d.get("next_cursor")

    # --- read ---
    def search(self, query="", object_type=None):
        """Search pages / databases. object_type: 'page' or 'database' to filter."""
        body = {"query": query, "page_size": 100}
        if object_type:
            body["filter"] = {"value": object_type, "property": "object"}
        return self._paginate("/search", body)

    def find_database(self, keyword):
        """Keyword -> single database (title-contains preferred). Raises if 0 or many."""
        dbs = [d for d in self.search(keyword, "database")
               if d.get("object") == "database"]
        cands = [d for d in dbs if keyword.lower() in db_title(d).lower()] or dbs
        if not cands:
            raise NotionError("not_found", f"no database matching '{keyword}' (is it shared?)")
        if len(cands) > 1:
            opts = ", ".join(db_title(d) for d in cands)
            raise NotionError("ambiguous", f"'{keyword}' matched multiple databases: {opts}")
        return cands[0]

    def query_database(self, db_id, filter=None, sorts=None):
        """Query a database, auto-paginated. filter / sorts are raw Notion API objects."""
        body = {"page_size": 100}
        if filter:
            body["filter"] = filter
        if sorts:
            body["sorts"] = sorts
        return self._paginate(f"/databases/{db_id}/query", body)

    def get_page(self, page_id):
        return self._request("GET", f"/pages/{page_id}")

    def get_database(self, db_id):
        return self._request("GET", f"/databases/{db_id}")

    # --- write ---
    def create_page(self, parent_db_id, properties):
        """Add a row to a database. Build `properties` with prop.* (below)."""
        return self._request("POST", "/pages", {
            "parent": {"database_id": parent_db_id},
            "properties": properties,
        })

    def update_page(self, page_id, properties):
        """Update a page's properties (including status)."""
        return self._request("PATCH", f"/pages/{page_id}", {"properties": properties})


# -- property read (API JSON -> clean value) ------------------------

def read_prop(p):
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in v or [])
    if t in ("select", "status"):
        return v["name"] if v else None
    if t == "multi_select":
        return [x["name"] for x in v or []]
    if t in ("number", "checkbox", "url", "email", "phone_number"):
        return v
    if t == "date":
        if not v:
            return None
        return v["start"] if not v.get("end") else {"start": v["start"], "end": v["end"]}
    if t == "people":
        return [x.get("name") or x.get("id") for x in v or []]
    if t == "relation":
        return [x["id"] for x in v or []]
    if t == "files":
        return [f.get("name") for f in v or []]
    if t == "unique_id":
        return f"{v.get('prefix') or ''}{v.get('number')}" if v else None
    if t in ("created_time", "last_edited_time"):
        return v
    if t in ("created_by", "last_edited_by"):
        return (v.get("name") or v.get("id")) if v else None
    if t == "formula":
        return v.get(v.get("type")) if v else None
    return v  # rollup and other rare types: returned as-is


def read_props(page):
    """A page's properties -> {name: clean value}."""
    return {name: read_prop(p) for name, p in page.get("properties", {}).items()}


# -- property write (value -> API JSON) -----------------------------

class prop:
    @staticmethod
    def title(text):
        return {"title": [{"text": {"content": text}}]}

    @staticmethod
    def rich_text(text):
        return {"rich_text": [{"text": {"content": text}}]}

    @staticmethod
    def status(name):
        return {"status": {"name": name}}

    @staticmethod
    def select(name):
        return {"select": {"name": name}}

    @staticmethod
    def multi_select(*names):
        return {"multi_select": [{"name": n} for n in names]}

    @staticmethod
    def number(n):
        return {"number": n}

    @staticmethod
    def checkbox(b):
        return {"checkbox": bool(b)}

    @staticmethod
    def date(start, end=None):
        return {"date": {"start": start, "end": end}}

    @staticmethod
    def relation(*ids):
        return {"relation": [{"id": i} for i in ids]}

    @staticmethod
    def people(*ids):
        return {"people": [{"id": i} for i in ids]}

    @staticmethod
    def url(value):
        return {"url": value}


# -- token setup (interactive, safe) --------------------------------

def _write_env_token(token):
    """Write NOTION_TOKEN into ~/.claude/.env: back up + replace if present, else append."""
    os.makedirs(os.path.dirname(HOME_ENV), exist_ok=True)
    lines = []
    if os.path.exists(HOME_ENV):
        with open(HOME_ENV, encoding="utf-8") as f:
            lines = f.read().splitlines()
        with open(HOME_ENV + ".bak", "w", encoding="utf-8") as f:
            f.write(("\n".join(lines) + "\n") if lines else "")
    out, replaced = [], False
    for ln in lines:
        if re.match(r"\s*NOTION_TOKEN\s*=", ln):
            out.append(f"NOTION_TOKEN={token}")
            replaced = True
        else:
            out.append(ln)
    if not replaced:
        out.append(f"NOTION_TOKEN={token}")
    with open(HOME_ENV, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def setup():
    """Interactive setup: paste token -> clean -> write ~/.claude/.env -> verify.
    Input is hidden (getpass); the token is never shown or echoed."""
    import getpass
    print("Create an Internal integration at https://www.notion.so/my-integrations, copy its secret.")
    raw = getpass.getpass("Paste your Notion token (hidden; paste then Enter): ")
    token = raw.strip().strip("\"'").strip()
    if not token:
        sys.exit("No token entered.")
    if not token.isascii():
        sys.exit("Token has non-ASCII characters (extra text copied?). Paste the token only.")
    if " " in token:
        sys.exit("Token contains a space. Paste the token only.")
    if not re.match(r"(ntn_|secret_)", token):
        print("Warning: does not look like a Notion token (usually starts with ntn_); writing anyway.")
    _write_env_token(token)
    print(f"Wrote {HOME_ENV} (token not shown).")
    try:
        Notion(token).search("")
        print("Connection OK, token is valid.")
        print("Reminder: share each page/database with the integration via ... -> Connections.")
    except NotionError as e:
        sys.exit(f"Written, but connection test failed: {e}")


# -- CLI ------------------------------------------------------------

def _cli(argv):
    if not argv:
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "setup":
        setup()
        return
    n = Notion()
    if cmd == "search":
        kw = rest[0] if rest else ""
        otype = rest[1] if len(rest) > 1 else None
        for r in n.search(kw, otype):
            obj = r.get("object")
            name = db_title(r) if obj == "database" else page_title(r)
            print(f"{obj:8} {r['id']}  {name}")
    elif cmd == "query":
        if not rest:
            sys.exit("usage: python3 notion.py query <db_id>")
        for row in n.query_database(rest[0]):
            print(read_props(row))
    else:
        sys.exit(f"unknown command: {cmd} (available: setup / search / query)")


if __name__ == "__main__":
    try:
        _cli(sys.argv[1:])
    except NotionError as e:
        sys.exit(f"Error: {e}")
