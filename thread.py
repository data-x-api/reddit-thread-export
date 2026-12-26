#!/usr/bin/env python3
"""Export a Reddit post with its comments and reply chains to CSV. No Reddit login. Python 3.9+, standard library only.

导出 Reddit 帖子、评论和回复层级到 CSV，不用登录 Reddit。
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Stay(HTTPRedirectHandler):
    """Follow no redirect: urllib would take the key along to another host."""

    def redirect_request(self, *_):
        return None


urlopen = build_opener(Stay).open

SOURCE = "gh-reddit-thread-export"
CALLER = "pypi-reddit-thread-export" if __package__ else SOURCE
SIGN_UP = f"https://dataxapi.com/signin/?ref={CALLER}&button={CALLER}"
API = "https://api.dataxapi.com/v1/"


class Stop(Exception):
    pass


class Journal:
    """Persist each page and reserve its maximum cost before sending the request."""

    def __init__(self, folder, inputs, limit):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ".pages.sqlite3"
        self.db = sqlite3.connect(path)
        self.limit = limit
        signature = json.dumps(inputs, sort_keys=True, default=str)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS job (id INTEGER PRIMARY KEY, inputs TEXT)")
            self.db.execute("INSERT OR IGNORE INTO job VALUES (1, ?)", (signature,))
            self.db.execute("""CREATE TABLE IF NOT EXISTS pages
                (request TEXT PRIMARY KEY, token TEXT, created REAL, cost TEXT, response TEXT)""")
        if self.db.execute("SELECT inputs FROM job").fetchone()[0] != signature:
            self.db.close()
            raise Stop("Different task or inputs. Use a new --out directory.")
        self.used = set()

    @property
    def total(self):
        return sum((Decimal(r[0]) for r in self.db.execute("SELECT cost FROM pages")), Decimal(0))

    def start(self, capability, params, price):
        request = json.dumps([capability, params], sort_keys=True)
        if request in self.used:
            raise Stop("Repeated request or cursor. Stopped to prevent a loop.")
        self.used.add(request)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            saved = self.db.execute("SELECT token, created, cost, response FROM pages WHERE request=?",
                                    (request,)).fetchone()
            if saved and saved[3] is not None:
                return request, None, json.loads(saved[3])
            if saved and time.time() - saved[1] > 23 * 3600:
                raise Stop("Unconfirmed request older than 23h. Check usage before starting a new run.")
            reserve = max(price, Decimal(saved[2])) if saved else price
            if self.total + reserve - (Decimal(saved[2]) if saved else 0) > self.limit:
                raise Stop("Reached --max-spend. Raise the cumulative limit to continue.")
            token = saved[0] if saved else str(uuid.uuid4())
            self.db.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?, NULL)",
                            (request, token, saved[1] if saved else time.time(), str(reserve)))
        return request, token, None

    def finish(self, request, body):
        with self.db:
            # A replay can report zero even when the original request was billed.
            amount = None if body.get("replayed") else body["meta"]["billing"].get("amount")
            self.db.execute("UPDATE pages SET cost=COALESCE(?,cost),response=? WHERE request=?",
                            (None if amount is None else str(amount), json.dumps(body), request))

    def release(self, request):
        """The API said this request was not charged: its reservation is given back."""
        with self.db:
            self.db.execute("DELETE FROM pages WHERE request=? AND response IS NULL", (request,))


def distinct(items, seen):
    for item in items:
        key = item.get("id")
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        yield item



class Client:
    def __init__(self, journal, key):
        self.journal, self.key = journal, key
        self.calls = 0
        self.at = "the start"
        self.more = []
        self.charged = Decimal(0)

    def call(self, endpoint, **params):
        price = PRICES[endpoint]
        ref, token, saved = self.journal.start(endpoint, params, price)
        if saved is not None:
            print(endpoint, "saved page")
            return saved
        if self.calls:
            time.sleep(1.1)
        request = Request(API + endpoint.replace(".", "/") + "?" + urlencode(dict(params, view="full")),
                          headers={"Authorization": "Bearer " + self.key, "X-Source": CALLER,
                                   "User-Agent": CALLER, "X-Max-Price": str(price), "Idempotency-Key": token})
        self.calls += 1
        for attempt in (1, 2):
            try:
                with urlopen(request, timeout=120) as response:
                    body = json.load(response)
                break
            except HTTPError as error:
                try:
                    answer = json.load(error)
                except ValueError:
                    answer = {}
                if attempt == 1 and answer.get("retry") in ("yes", "once", "same_key"):
                    time.sleep(min(int(answer.get("retry_after_seconds") or 3), 30))
                    continue  # the same Idempotency-Key: never charged twice
                if answer.get("charged") is False and answer.get("retry") != "same_key":
                    self.journal.release(ref)
                raise Stop(f"{endpoint}: {answer.get('message') or f'HTTP {error.code}'}")
            except (OSError, ValueError):
                raise Stop(f"{endpoint} interrupted. Retry with the same folder and account.")
        self.journal.finish(ref, body)
        amount = Decimal(str(body["meta"]["billing"]["amount"]))
        self.charged += amount
        print(f"{endpoint} USD {amount}")
        return body

    def pages(self, endpoint, count, into=None, **params):
        """All pages in one list; given a list, what came before a stop stays in it."""
        into, seen = [] if into is None else into, set()
        for page in range(1, count + 1):
            self.at = f"{endpoint} page {page} of {count}"
            body = self.call(endpoint, **params)
            items = body["data"]["items"]
            info = body.get("page") or {}
            print(f"Page {page}, received {len(items)}, more={info.get('has_more')}")
            into.extend(distinct(items, seen))
            if not info.get("has_more"):
                return into
            if not info.get("next_cursor"):
                raise Stop("Next page requested but the cursor is missing.")
            params["cursor"] = info["next_cursor"]
        self.more.append(f"{endpoint} after page {count}")
        return into


def cell(value):
    if isinstance(value, str) and value.strip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def table(folder, name, columns, rows):
    path = folder / (name + ".csv")
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns.split())
        for row in rows:
            writer.writerow([cell(row.get(k)) for k in columns.split()])
    tmp.replace(path)
    print(f"{name}.csv {len(rows)} rows")


def positive(value):
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return int(value)


def discussion(folder, post, items):
    index = {row["id"]: row for row in items}
    rows = []
    for item in items:
        if item.get("post_id") != post:
            raise Stop("A comment did not match the requested post.")
        depth, visited, node = 0, set(), item
        problem = None
        while node.get("parent_id"):
            target = node["parent_id"]
            if target in visited or target not in index:
                problem = "cycle" if target in visited else "missing_parent"
                break
            visited.add(target)
            node = index[target]
            depth += 1
        if not problem and item.get("root_id") and item["root_id"] != node["id"]:
            problem = "root_mismatch"
        rows.append(dict(item, depth=None if problem else depth, problem=problem,
                         score=(item.get("ext") or {}).get("score"), likes=(item.get("metrics") or {}).get("likes")))
    table(folder, "comments", "post_id id parent_id root_id depth problem published_at text score url", rows)
    table(folder, "unresolved", "post_id id parent_id root_id problem", [r for r in rows if r["problem"]])
    print("Direct", sum(r["depth"] == 0 for r in rows), "linked replies", sum(bool(r["depth"]) for r in rows))


POST = "reddit.posts.get"
COMMENTS = "reddit.posts.comments.list"
PRICES = {POST: Decimal("0.002"), COMMENTS: Decimal("0.002")}


def options(parser, argv):
    parser.add_argument("post", help="Reddit post URL or t3_ ID")
    parser.add_argument("--pages", type=positive, default=2)
    parser.add_argument("--sort", choices=["best", "latest", "popular"], default="best")
    args = parser.parse_args(argv)
    match = re.match(r"https://(?:www\.|old\.)?reddit\.com/(?:r/[^/]+/)?comments/([a-z0-9]+)(?:[/?#]|$)", args.post)
    if match:
        args.post = "t3_" + match[1]
    if re.search(r"reddit\.com/r/[^/\s]+/s/", args.post):
        parser.error("this is the app's short share link; open it in a browser and copy the address it turns into, with /comments/ in it "
                     "/ 这是 App 分享的短链接，请先在浏览器打开，再复制地址栏里带 /comments/ 的链接")
    if not re.fullmatch("t3_[a-z0-9]+", args.post):
        parser.error("provide the full post URL or t3_ ID")
    return args, {POST: 1, COMMENTS: args.pages}


def run(client, args):
    client.at = "the post"
    post = client.call(POST, id=args.post)["data"]["item"]
    if post.get("id") != args.post:
        raise Stop("Post ID mismatch.")
    table(args.out, "post", "id url title text published_at", [post])
    comments = []
    try:
        client.pages(COMMENTS, args.pages, comments, id=post["id"], sort=args.sort)
    finally:  # stopped halfway: the pages that came are in the tables
        if comments or not sys.exc_info()[0]:
            discussion(args.out, post["id"], comments)


def load_env(path):
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))


def agreed(yes):
    """The quote comes first; money is spent only once the person agrees."""
    if yes:
        return True
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("Quote only, nothing was spent. Add --yes to run. / 只是报价，没有花钱，加 --yes 才开始。")
        return False
    try:
        return input("Start? / 开始吗？ [y/N] ").strip().lower() in ("y", "yes", "是", "好")
    except (EOFError, KeyboardInterrupt):
        return False


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):  # lines stay in order in a log; a character the terminal lacks is no error
        sys.stdout.reconfigure(line_buffering=True, errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--yes", action="store_true", help="authorize requests and resume this folder")
    parser.add_argument("--max-spend", type=Decimal, help="cumulative USD ceiling including saved pages")
    args, plan = options(parser, argv)
    maximum = sum(PRICES[e] * count for e, count in plan.items())
    limit = args.max_spend if args.max_spend is not None else maximum
    if not limit.is_finite() or limit <= 0:
        parser.error("use a positive, finite USD ceiling")
    for endpoint, count in plan.items():
        print(f"{count} x {endpoint} @ USD {PRICES[endpoint]}")
    print(f"Plan up to USD {maximum}. Budget USD {limit}.")
    print("Failed calls are not charged. / 失败不收费。")
    for file in (Path(".env"), Path(__file__).resolve().parent / ".env"):
        load_env(file)
    key = os.environ.get("DATAXAPI_API_KEY", "").strip()
    if not key:
        print(f"Get a key (free trial, no card) / 领 Key（注册可免费试用，不用绑卡）: {SIGN_UP}")
        print("Then set DATAXAPI_API_KEY, or put it in .env in this folder. / 填进环境变量或当前文件夹的 .env")
        return 2 if args.yes else 0
    if not agreed(args.yes):
        return 0
    inputs = {k: v for k, v in vars(args).items() if k not in ("out", "max_spend", "yes")}
    journal, client = None, None
    try:
        journal = Journal(args.out, [SOURCE, inputs], limit)
        client = Client(journal, key)
        run(client, args)
        for place in client.more:
            print(f"More remain: {place}. For more, raise the page count and use a new --out. / 后面还有，要更多就调大页数、换一个 --out。")
        return 0
    except (Stop, KeyboardInterrupt, OSError, sqlite3.Error, KeyError, ValueError) as exc:
        print("Stopped.", str(exc) if isinstance(exc, Stop) else type(exc).__name__, file=sys.stderr)
        if client:
            print(f"Not everything was fetched: it stopped at {client.at}. Run the same command again to go on; saved pages are not charged again. "
                  "/ 没取全，同一条命令再跑就接着取，取到的页不再收费。", file=sys.stderr)
        return 1
    finally:
        if client:
            print(f"Requests {client.calls}, confirmed USD {client.charged}, including reserves USD {journal.total}")
            journal.db.close()


if __name__ == "__main__":
    sys.exit(main())
