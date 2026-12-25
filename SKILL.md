---
name: reddit-thread-export
description: Export a Reddit discussion and resolve reply chains. Use when asked to export a Reddit post with threaded comments, links and unresolved parents to CSV.
---

## Export a Reddit discussion and resolve reply chains

Use `thread.py` from this repository. Read the input and field guide in README.md. Preview without `--yes`, show the chosen input, page limits and maximum cost, and wait for approval. Add `--yes` only after approval. Use DATAXAPI_API_KEY from the environment or a `.env` in the current folder. Never print it.

reddit.posts.get → reddit.posts.comments.list

Use the same private output folder to resume. Stop on a rejected cursor or budget limit. Report the input type, pages actually read, counts per CSV, unresolved rows, total spend, remaining work and folder. Distinguish a partial page range from a complete export. Report only aggregates unless rows were requested.
