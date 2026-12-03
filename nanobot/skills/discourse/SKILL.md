---
name: discourse
description: "Search and read Discourse forums the user has connected (e.g. shuiyuan / 水源社区, GCAC). Use for questions about forum discussions, posts, or 'is there anything on <forum> about X'. Search is relevance-ranked full-text — search by concept, not exact keywords."
metadata: {"nanobot":{"emoji":"🗣️"}}
---

# Discourse Skill

Read-only access to connected Discourse forums via three tools. Available only
when at least one forum is connected in **Settings → Integrations → Discourse
forums** (each with a browser session cookie). No password is stored; if calls
report the session expired, ask the user to reconnect that forum.

## Tools

- `discourse_list_sites` — the connected forums (name + URL). Call first when
  you don't know which forum name to use.
- `discourse_search(query, site?, max_results?)` — relevance-ranked full-text
  search. Returns matching **topics** with title, category, tags, a matching
  excerpt, reply count, and the topic id/URL.
- `discourse_read_topic(topic, site?, max_posts?)` — read a thread by id or URL:
  the original post and replies as text.

## How to search well (this is the point)

Search is **relevance-ranked with stemming**, so:

- Search by **concept / natural language**, not the exact words you expect in a
  post. "转专业 流程" surfaces threads that never say those exact words.
- If the first query returns too little, **retry with broader or alternative
  wording** (synonyms, English↔中文, drop rare qualifiers) rather than giving up.
- Read the returned **excerpts** to judge which topics are actually relevant
  before opening them — the top hit is not always the best.
- Discourse operators refine results: `in:title`, `category:<name>`, `#<tag>`,
  `order:latest`, `after:2025-01-01`.

## Typical flow

1. `discourse_list_sites` (if unsure which forum).
2. `discourse_search(query="<concept>", site="shuiyuan")` → scan topics/excerpts.
3. `discourse_read_topic(topic=<id-or-url>, site="shuiyuan")` → read the thread,
   then answer with a Markdown link to the returned topic title/URL next to the
   claim it supports.

## Notes

- Multiple forums can be connected (e.g. shuiyuan, GCAC); pass `site` to choose.
  If only one is connected, `site` is optional.
- These tools are read-only: they never post, reply, like, or edit.
- Every answer based on forum content must link the exact returned topic URL.
  Never cite only the forum name or forum home page when a topic URL is available.
