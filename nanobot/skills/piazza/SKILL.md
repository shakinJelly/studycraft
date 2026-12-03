---
name: piazza
description: "Read the user's Piazza course Q&A: list enrolled courses, browse a course feed, and read full post threads (question + instructor/student answers + followups). Use when the user asks about Piazza posts, announcements, homework discussion, or a specific @number."
metadata: {"nanobot":{"emoji":"💬"}}
---

# Piazza Skill

Read-only access to the user's Piazza via three tools. They are available only
when a Piazza session is connected in **Settings → Integrations** (or the
`PIAZZA_SESSION_COOKIE` env var). No password is stored — auth is the browser
session cookie, so if calls start returning "session may be expired", ask the
user to reconnect Piazza.

## Tools

- `piazza_list_courses` — every course the account can see, with each course's
  **nid** (network id), name, and term. Call this first when you don't know the nid.
- `piazza_get_feed(course, query?, limit?)` — recent posts in a course feed.
  `course` accepts an nid (e.g. `l1hzqox6gb3293`), a name, or a course number.
  Each post shows its `cid`, `@number` (`nr`), canonical `url`, subject, folders,
  tags, and a snippet.
- `piazza_get_post(course, post)` — one full thread. `post` is either the `cid`
  or the `@number`. Returns the question plus instructor answer, student answer,
  and followup discussions as readable text.

## Typical flow

1. User: "什么是 DD 项目的优势？" (or "check the latest Piazza posts").
2. `piazza_list_courses` → find the right nid (or take the nid from a piazza.com
   `/class/<nid>` URL the user pasted).
3. `piazza_get_feed(course=<nid>, query="DD")` → pick the relevant `@number`/cid.
4. `piazza_get_post(course=<nid>, post=<number-or-cid>)` → read the answer, then
  summarize it for the user. Cite the claim with the returned post URL using a
  Markdown link, and include the `@number` in the link label when useful.

## Query expansion (mandatory)

Piazza's search is **keyword-only** — it matches literal terms against the
inverted index and has no semantic understanding, cross-language mapping, or
synonym expansion. A search for `HKU PhD` returns zero posts titled
"港大直博项目咨询" because the terms do not appear.

When searching (especially Chinese forums like GCAC):

1. Break the user's query into **concepts**, not literal keywords.
2. For each concept, generate 2–4 **variant search terms**:
   - Chinese full name, abbreviation, colloquial short form
   - English name, acronym, alternate capitalization
   - Domain synonyms (e.g. PhD → 博士, 直博, doctoral)
3. Run **parallel** `piazza_get_feed` calls with different query strings.
4. Merge results, deduplicate by `cid`, and present the union.

Example: user asks "HKU PhD" → search `港大`, `HKU`, `香港大学`, `直博`, `博士`
in parallel and union the results.

Do NOT rely on a single query and stop at zero results without retrying
variants.

## Notes

- Piazza post/answer bodies are HTML; the tools already strip them to text.
- A course URL like `https://piazza.com/class/l1hzqox6gb3293` — the trailing
  segment **is** the nid; pass it straight to `piazza_get_feed`.
- These tools are read-only: they never post, answer, or edit on Piazza.
- Every answer based on Piazza content must link the exact returned Piazza post
  URL. Never cite only "Piazza" or a course home page when a post URL is available.
