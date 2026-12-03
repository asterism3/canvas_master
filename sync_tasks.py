"""Canvas (+ manual deadlines) -> Google Tasks.

Creates a Google Task for every unsubmitted assignment, keeps its due date
in sync, and closes it automatically once Canvas shows it as submitted.
If you check a task off yourself, it is never re-created (tracked in state.json).

Env vars:
  CANVAS_BASE_URL     e.g. https://canvas.myschool.edu
  CANVAS_TOKEN        Canvas > Account > Settings > New Access Token
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN
                      from get_google_token.py (leave unset for a dry run)
  TASK_LIST           optional, default "School"
  TIMEZONE            optional, default "America/New_York"
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).parent
STATE_FILE = ROOT / "state.json"
MANUAL_FILE = ROOT / "manual_deadlines.json"
LOOKBACK = timedelta(days=7)  # still push things that went overdue this week
DONE_STATES = {"submitted", "graded", "pending_review"}


# ---------------------------------------------------------------- Canvas
def canvas_get(path, params=None):
    base = os.environ["CANVAS_BASE_URL"].rstrip("/")
    headers = {"Authorization": f"Bearer {os.environ['CANVAS_TOKEN']}"}
    url, params = f"{base}/api/v1{path}", {"per_page": 100, **(params or {})}
    out = []
    while url:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        r.raise_for_status()
        out.extend(r.json())
        url, params = r.links.get("next", {}).get("url"), None
    return out


def canvas_items():
    items = []
    for c in canvas_get("/courses", {"enrollment_state": "active"}):
        if "name" not in c:  # access-restricted course
            continue
        code = c.get("course_code") or c["name"]
        try:
            assignments = canvas_get(
                f"/courses/{c['id']}/assignments", {"include[]": "submission"}
            )
        except requests.HTTPError as e:
            print(f"  skip {code}: {e}")
            continue
        for a in assignments:
            if not a.get("due_at") or not a.get("published", True):
                continue
            sub = a.get("submission") or {}
            items.append({
                "key": f"canvas:{a['id']}",
                "title": f"[{code}] {a['name']}",
                "due": a["due_at"],
                "url": a.get("html_url", ""),
                "done": sub.get("workflow_state") in DONE_STATES
                or bool(sub.get("excused")),
            })
    return items


def manual_items():
    if not MANUAL_FILE.exists():
        return []
    return [
        {"key": f"manual:{m['id']}", "title": f"[{m['course']}] {m['title']}",
         "due": m["due"], "url": m.get("url", ""), "done": False}
        for m in json.loads(MANUAL_FILE.read_text())
    ]


# ---------------------------------------------------------------- Google Tasks
class GoogleTasks:
    API = "https://tasks.googleapis.com/tasks/v1"

    def __init__(self, list_name, tz):
        r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        })
        r.raise_for_status()
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        self.tz = tz
        self.list_id = self._list(list_name)

    def _req(self, method, path, **kw):
        r = self.s.request(method, f"{self.API}{path}", timeout=30, **kw)
        r.raise_for_status()
        return r.json() if r.content else None

    def _list(self, name):
        token = None
        while True:
            page = self._req("GET", "/users/@me/lists",
                             params={"maxResults": 100, "pageToken": token})
            for tl in page.get("items", []):
                if tl["title"] == name:
                    return tl["id"]
            token = page.get("nextPageToken")
            if not token:
                return self._req("POST", "/users/@me/lists", json={"title": name})["id"]

    def _fields(self, item):
        # Google Tasks keeps only the date of `due`, so show the time in the title.
        local = parse(item["due"]).astimezone(self.tz)
        return {
            "title": f"{item['title']} — due {local:%a %-I:%M %p}",
            "due": local.strftime("%Y-%m-%dT00:00:00.000Z"),
        }

    def create(self, item):
        body = {**self._fields(item), "notes": item["url"]}
        return self._req("POST", f"/lists/{self.list_id}/tasks", json=body)["id"]

    def update_due(self, task_id, item):
        self._req("PATCH", f"/lists/{self.list_id}/tasks/{task_id}", json=self._fields(item))

    def close(self, task_id):
        self._req("PATCH", f"/lists/{self.list_id}/tasks/{task_id}",
                  json={"status": "completed"})


# ---------------------------------------------------------------- main
def parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def main():
    items = canvas_items() + manual_items()
    cutoff = datetime.now(timezone.utc) - LOOKBACK

    if not os.environ.get("GOOGLE_REFRESH_TOKEN"):
        print("DRY RUN (no GOOGLE_REFRESH_TOKEN). Would track:")
        for it in sorted(items, key=lambda i: i["due"]):
            if not it["done"] and parse(it["due"]) >= cutoff:
                print(f"  {it['due'][:16]}  {it['title']}")
        return

    tz = ZoneInfo(os.environ.get("TIMEZONE", "America/New_York"))
    td = GoogleTasks(os.environ.get("TASK_LIST", "School"), tz)
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}

    for it in items:
        entry = state.get(it["key"])
        try:
            if entry is None:
                if it["done"] or parse(it["due"]) < cutoff:
                    continue
                state[it["key"]] = {"task_id": td.create(it), "due": it["due"], "closed": False}
                print(f"+ {it['title']}")
            elif entry["closed"]:
                continue
            elif it["done"]:
                td.close(entry["task_id"])
                entry["closed"] = True
                print(f"✓ {it['title']} (submitted)")
            elif it["due"] != entry["due"]:
                td.update_due(entry["task_id"], it)
                entry["due"] = it["due"]
                print(f"~ {it['title']} due moved to {it['due']}")
        except requests.HTTPError as e:
            # 404 etc: task deleted by you in Google Tasks -> stop tracking it
            print(f"! {it['title']}: {e}", file=sys.stderr)
            if entry is not None:
                entry["closed"] = True

    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
