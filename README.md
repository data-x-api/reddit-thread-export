# How do I export a Reddit thread with reply links intact?

Give the script a Reddit post URL or `t3_` ID. It writes the post, a table of comments and replies, and a list of unresolved parents. No Reddit login, app registration or cookies. Python 3.9+, standard library only. The offline preview costs nothing. The default run costs at most $0.006 at the prices checked on 2026-12-25. Failed calls are not charged.

**导出 Reddit 帖子和评论到 CSV**：给帖子链接，取原帖、评论和谁回复谁，不用登录 Reddit，默认一次最多 $0.006。

One thread with its reply structure: this tool. Posts and comments for keywords across Reddit, X, TikTok and others: [social-media-export](https://github.com/data-x-api/social-media-export).

```sh
git clone https://github.com/data-x-api/reddit-thread-export.git
cd reddit-thread-export
python3 thread.py https://www.reddit.com/r/nasa/comments/1nnrvkr/
python3 thread.py https://www.reddit.com/r/nasa/comments/1nnrvkr/ --max-spend 0.004 --yes
python3 thread.py https://www.reddit.com/r/nasa/comments/1nnrvkr/ --max-spend 0.006 --yes
```

No code to download with [uv](https://docs.astral.sh/uv/): `uvx reddit-thread-export https://www.reddit.com/r/nasa/comments/1nnrvkr/`, or `pipx install reddit-thread-export`, with the same options.

Copy the address of the post from your browser. The Reddit app shares a short `/s/` link instead: open that in a browser first and copy the address it turns into.

It prints the most the run can cost and starts once you type `y`, or right away with `--yes`.

One post lookup and up to two comment pages at $0.002 each. Set `--pages` before starting a batch. Choose `--sort best` (default), `latest` or `popular`. A page can include several reply levels. Some branches are omitted even if you reach the last page.

In a [separate test on two other threads](https://dev.to/dataxapi/how-much-does-a-second-page-of-reddit-comments-buy-1274), fetching one more page per thread added 7 top-level comments, 9 replies and 12 previously unseen account IDs in total.

| File | How to verify a thread |
| --- | --- |
| post.csv | Open url to check the source. id is the post ID used in the comment request. |
| comments.csv | Join post_id to post.id and parent_id to another comment's id. root_id identifies the top comment. Direct comments have depth 0. The url opens the comment. A hidden score stays blank. |
| unresolved.csv | A missing parent, a cycle or a conflicting root leaves depth blank. problem explains why. |

**Python run on 2026-12-21.** The example returned 1 post and 8 + 8 comments. Across 16 unique IDs, 10 were direct comments and 6 were linked replies. All 16 had source URLs. No unresolved parents in these two pages. More pages were available. The $0.004 stop left one page to fetch for $0.002. Running again made zero new requests.

## Resume safely

Set `DATAXAPI_API_KEY` in the environment, or in a `.env` in the current folder, with your [DataXAPI key](https://dataxapi.com/signin/?ref=gh-reddit-thread-export) (free trial, no card). It is sent to `api.dataxapi.com` only. If a run stops early it says at which page and exits with 1; run the same command again to go on. Keep the same account, inputs and `--out` directory (default `out`). Increase only the cumulative `--max-spend` to continue. Each request has a price ceiling and a token. A pending request reserves its ceiling and can reuse its token for 23 hours. Check usage before restarting after that. Each successful page is saved in `.pages.sqlite3` before CSV assembly. Keep this private and use one process per folder. If a cursor expires, keep the first batch and use another directory to fetch a fresh snapshot. Rankings may change.

Reddit 讨论导出。输入帖子链接（浏览器地址栏里那条；App 分享的 `/s/` 短链接，先在浏览器打开再复制），先算价，再取原帖和评论树。用 parent_id 找直接回复对象，缺父项的行单列，避免误算成一级评论。链接和编号按文本导入表格。

## Offline checks

Install the optional agent skill with `npx skills add data-x-api/reddit-thread-export`. The Python script runs without the skill.

`python3 -m unittest discover tests` uses synthetic records and a temporary folder. [Sample table](examples/comments.csv) (synthetic). The live check used in-memory storage and retained only totals. Requests carry `X-Source: gh-reddit-thread-export`. See [current prices](https://dataxapi.com/prices.json?ref=gh-reddit-thread-export) and [API quickstart](https://dataxapi.com/docs/quickstart/?ref=gh-reddit-thread-export).
