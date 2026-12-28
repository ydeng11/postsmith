# Reviewing published posts

Read this when the author asks how a post did, why one did better than another, or what to change next. It covers the author's own posts and the numbers their own account shows. Reading other people's posts is “Comparable-post research” in `SKILL.md`.

Most of what a small account's numbers seem to say is noise. The work here is to say what the numbers support and refuse the rest.

## Get the numbers

Ask the author for them: a screenshot of the post's data page, an export, or the figures typed out. Read them from a signed-in browser only when asked. Never estimate a missing number, and never read an exact figure out of a rounded one such as 「1万+」: leave that count out.

Keep them in one file in the project, `results.json`, with one entry per post, so the next review has a history. When you read a post's numbers again, replace its entry; the script refuses two entries with one name.

```json
[
  {"note": "石蟹的季节到了", "read_on": "2026-12-20", "form": "photo story",
   "impressions": 8200, "reads": 910, "likes": 64, "saves": 41, "comments": 9,
   "shares": 12, "follows": 5}
]
```

`note`, `impressions` and `reads` are required. Leave out any other count the platform does not show; the script ignores keys it does not know, such as `read_on` and `form`. Map the platform's own labels by meaning. On Xiaohongshu, 曝光 is impressions and 观看 or 阅读 is reads. These labels were not checked in a live creator account, so confirm them with the author's screenshot. Numbers keep moving for days after a post, so record when they were read and compare posts at a similar age.

## Work out the rates with code

```bash
python3 <skill-dir>/scripts/review_notes.py results.json
```

It gives each note's rates and, for a readable note, each rate as a multiple of the author's own median. `open` is reads per impression. `like`, `save`, `comment`, `share` and `follow` are each per read. State a rate only when the script returned it.

The script applies two floors, and both are this skill's choices, not platform figures:

- A note under 1,000 impressions or under 100 reads is marked unreadable. With a few dozen reads, one like moves a rate by whole points.
- No median is given from fewer than five readable notes, because the median of three notes is one note.

`--min-impressions`, `--min-reads` and `--min-notes` change the floors. Change one only when the author asks, and say that you did.

The baseline is the author's own median. Do not quote a “healthy” click or engagement rate: the platform publishes none, and the ranges that circulate come with no source.

## Read one post from the top down

Each layer has one part of the post behind it. Stop at the first layer that sits well below the author's median, because everything under it is starved by it.

| Layer | Rate | What the reader saw |
|---|---|---|
| Shown | impressions | The platform's distribution. One post tells you nothing about it. |
| Opened | `open` | The cover and the title, and nothing else. |
| Valued | `like`, `save`, `comment`, `share` | The body and the images. Saves follow use, likes follow feeling. |
| Followed | `follow` | The post together with the profile the reader landed on. |

A post with a normal `open` and low `save` has a working cover and a body that did not pay it off. A post with a low `open` cannot be judged on its body at all.

## What the numbers can support

- One post below the median is one post. Say a direction does not work only after three posts in that direction, all readable, all below the median.
- Never give a cause. Three strong posts that share a posting time also share a topic, a week and a mood. Say that they coincide, and offer the cause as a guess to test.
- Never predict a number. Say what to change and that the next post tests it.
- Ask what else happened before reading a jump or a drop: a holiday, a platform event, a repost by a larger account.
- When the author presses for a conclusion the notes cannot give, offer one hypothesis, label it a guess, and say what would test it.

## Deliver

Give the numbers the script returned, the first weak layer if there is one, and one or two things to try next. Name what you could not read and why.

When a form the author used clears their median across three readable posts, record it under “Learn from posts the user shares” in `SKILL.md`, with the author's own posts as its sources. What the author's results say about their voice goes in the voice file.
