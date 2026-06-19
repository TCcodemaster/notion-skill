---
name: notion
description: Operate Notion through the official REST API (search, query databases, read/update/create pages) instead of the claude.ai connector (which is slow and drops results). Use when the user wants to query Notion, find a page/database, list a database's contents, read a page's properties, add a row, change a status/field, or mentions "Notion". Global skill.
---

# notion (operate Notion via the official API)

Use `notion.py` (standard library only, no dependencies) to talk to the
official Notion REST API. **Do not use the claude.ai Notion connector** — it
drops data and is slow.

The client lives in this skill's folder: `~/.claude/skills/notion/notion.py`

## Prerequisites

- **Token**: `NOTION_TOKEN` in `~/.claude/.env` (or an env var). `notion.py`
  reads it itself and never prints it.
- **Access**: each target page / database must be **shared with the
  integration** in Notion, or the API can't see it. If a search returns
  nothing, remind the user to share it.

## First run: guide the user to set the token

If an operation reports `NotionError: no_token` (or the user has never set a
token), **stop and guide the user to set it themselves — do not retry in a
loop, and do not handle the token on their behalf**:

1. Have the user create an Internal integration at
   <https://www.notion.so/my-integrations> and copy the **Internal Integration
   Secret** (starts with `ntn_`).
2. Ask the user to run this interactive command **themselves** and paste the
   token at the prompt:
   ```bash
   python3 ~/.claude/skills/notion/notion.py setup
   ```
   It hides input, strips whitespace, rejects non-ASCII, writes
   `~/.claude/.env`, and verifies the connection. **Do not collect the token
   yourself or echo it into a command** — it must not appear in the chat.
3. Remind them to share each page / database with the integration via
   `... -> Connections` in Notion.
4. On success `setup` prints "Connection OK".

## Common operations

`cd ~/.claude/skills/notion` first (so `import notion` resolves), or add that
dir to `sys.path` inside a snippet.

### Search pages / databases (fastest via CLI)

```bash
python3 ~/.claude/skills/notion/notion.py search "keyword"            # pages + databases
python3 ~/.claude/skills/notion/notion.py search "keyword" database   # databases only
```
Each line: `object_type  id  title`. Use this to grab a database id.

### Dump a database's rows

```bash
python3 ~/.claude/skills/notion/notion.py query <db_id>
```

### Anything richer (filter/sort, read props, create, update) -> small Python

```python
import sys; sys.path.insert(0, "/Users/USERNAME/.claude/skills/notion")
from notion import Notion, prop, read_props

n = Notion()
db = n.find_database("Projects")

rows = n.query_database(db["id"],
    filter={"property": "Status", "status": {"equals": "Todo"}},
    sorts=[{"property": "Due", "direction": "ascending"}])
for r in rows:
    print(read_props(r))                      # all properties -> clean dict

n.create_page(db["id"], {
    "Name": prop.title("New task"),
    "Status": prop.status("Todo"),
    "Tags": prop.multi_select("A", "B"),
    "Due": prop.date("2026-06-30"),
})

n.update_page(page_id, {"Status": prop.status("Done")})
```

## API cheat sheet

- Read: `search(query, type=None)`, `find_database(keyword)`,
  `query_database(db_id, filter, sorts)`, `get_page(id)`, `get_database(id)`
- Read properties: `read_props(page)` -> `{name: value}`; `read_prop(p)`
- Write: `create_page(db_id, props)`, `update_page(page_id, props)`
- Build properties: `prop.title/rich_text/status/select/multi_select/number/checkbox/date/relation/people/url`

## Reporting

- Report results concisely. For read-only queries just list the key points.
- Confirm with the user before any write (create/update).
- Errors are `NotionError` (with Notion's code/message); report them as-is.

## Personal example

`examples/tasks.py` shows how to list "tasks in a database with given
statuses" using this client — change the status values to your own.
