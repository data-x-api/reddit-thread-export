# How do I export a Reddit thread with reply links intact?

Give the script a Reddit post URL or `t3_` ID. It writes the post, a table of comments and replies, and a list of unresolved parents. No Reddit login or cookies. Python 3.9+, standard library only. The offline preview costs nothing. The default run costs at most $0.006 at the prices checked on 2026-12-21.

```sh
git clone https://github.com/data-x-api/reddit-thread-export.git
cd reddit-thread-export
python3 thread.py https://www.reddit.com/r/nasa/comments/1nnrvkr/
python3 thread.py t3_1nnrvkr --max-spend 0.004 --yes
python3 thread.py t3_1nnrvkr --max-spend 0.006 --yes
```

One post lookup and up to two comment pages at $0.002 each. Set `--pages` before starting a batch. Choose `--sort best` (default), `latest` or `popular`. A page can include several reply levels. Some branches are omitted even if you reach the last page.

| File | How to verify a thread |
| --- | --- |
| post.csv | Open url to check the source. id is the post ID used in the comment request. |
| comments.csv | Join post_id to post.id and parent_id to another comment's id. root_id identifies the top comment. Direct comments have depth 0. The url opens the comment. A hidden score stays blank. |
| unresolved.csv | A missing parent, a cycle or a conflicting root leaves depth blank. problem explains why. |

**Python run on 2026-12-21.** The example returned 1 post and 8 + 8 comments. Across 16 unique IDs, 10 were direct comments and 6 were linked replies. All 16 had source URLs. No unresolved parents in these two pages. More pages were available. The $0.004 stop left one page to fetch for $0.002. Running again made zero new requests.

## Resume safely

Set `DATAXAPI_API_KEY` in the environment with your [DataXAPI key](https://dataxapi.com/signin/?ref=gh-reddit-thread-export). Preview without `--yes`. Keep the same account, inputs and `--out` directory (default `out`). Increase only the cumulative `--max-spend` to continue. Each request has a price ceiling and a token. A pending request reserves its ceiling and can reuse its token for 23 hours. Check usage before restarting after that. Each successful page is saved in `.pages.sqlite3` before CSV assembly. Keep this private and use one process per folder. If a cursor expires, keep the first batch and use another directory to fetch a fresh snapshot. Rankings may change.

Reddit 讨论导出。输入帖子链接，先算价，再取原帖和评论树。用 parent_id 找直接回复对象，缺父项的行单列，避免误算成一级评论。链接和编号按文本导入表格。

## Offline checks

Install the optional agent skill with `npx skills add data-x-api/reddit-thread-export`. The Python script runs without the skill.

`python3 -m unittest discover tests` uses synthetic records and a temporary folder. [Sample table](examples/comments.csv) (synthetic). The live check used in-memory storage and retained only totals. Requests carry `X-Source: gh-reddit-thread-export`. See [current prices](https://dataxapi.com/prices.json?ref=gh-reddit-thread-export) and [API quickstart](https://dataxapi.com/docs/quickstart/?ref=gh-reddit-thread-export).
