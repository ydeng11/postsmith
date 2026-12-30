# postsmith

postsmith holds `social-post-writer`, an agent skill that turns a rough thought, notes, photos or a draft into a social post that sounds like you. It writes for Xiaohongshu (RedNote), Instagram, Pinterest, Reddit and X, and works in any agent that loads `SKILL.md` skills.

## What it does

- Drafts a new post by finding the concrete moments in your material, opening several angles, and showing two or three drafts that differ in angle and form, with the one it would post.
- Improves, shortens or adapts a draft you already have, keeping your wording, slang and stance. A narrow request, such as one layout fix, gets only that change.
- Proofreads or fact-checks only when you ask, either on its own or alongside drafting.
- Builds image cards or a carousel on request, and checks the rendered cards for overflow, overlap and contrast.
- Learns reusable post forms from posts you share, or finds authors whose posts keep doing well for the size of their following, and keeps those forms in your project's `patterns.md`.
- Reviews how your published posts did from your own account's numbers, compared with your own median.
- Publishes only when you ask, and stops before the final publish button to confirm with you.

It never invents your experiences, quotes or events. Where a draft needs a detail only you know, it leaves a gap for you to fill.

## Install

Clone the repo and link the skill into your agent's skill folder:

```bash
git clone https://github.com/ydeng11/postsmith.git
ln -s "$PWD/postsmith/skills/social-post-writer" <your-agent-skills-folder>/social-post-writer
```

Restart the agent afterwards so its skill list refreshes. A symlink picks up changes after a `git pull`; copy the folder instead if you want to pin a version.

The text checks need only Python 3 and its standard library. These optional features need more:

| Feature | Needs |
| --- | --- |
| Preparing and cropping phone photos (`prepare_photos.py`) | Pillow, plus pillow-heif for HEIC: `python3 -m pip install Pillow pillow-heif` |
| Rendering and checking image cards (`card_boxes.js`, `check_cards.py`) | A browser the agent can drive, such as Playwright or Chrome |
| Publishing | A signed-in browser or service tool the agent can use |

## Usage

```text
Use social-post-writer to turn these notes into a casual Xiaohongshu post. Ask me questions before drafting.
Use social-post-writer to make this draft better for X.
Use social-post-writer to write a caption for these photos.
Use social-post-writer to proofread this caption only, keeping my slang and rough voice.
Use social-post-writer to fact-check this post and list sourced corrections without rewriting it.
Use social-post-writer to make a 6-card carousel from this post.
Use social-post-writer to learn the form of these three posts I like.
Use social-post-writer to review how my last five notes did. Here are their numbers.
```

Preparing a post or an image package never authorizes publishing it.

## What's in the skill

```text
skills/social-post-writer/
  SKILL.md              # the workflow the agent follows
  agents/openai.yaml    # display name and default prompt
  references/           # one guide per platform, plus image packages and post review
  scripts/
    check_post.py       # length targets (X and Xiaohongshu counted as they count), kept text, placeholders
    check_cards.py      # rendered card geometry: overflow, overlap, contrast, blank space
    card_boxes.js       # collects card boxes in the browser for check_cards.py
    prepare_photos.py   # phone photos to upload JPEGs without location data, cropped by recipe, plus copies to view
    check_patterns.py   # checks patterns.md and exports one entry for sharing
    rank_authors.py     # ranks authors by likes per follower
    review_notes.py     # each published note's rates against your own median
```

Each platform guide gives that platform's format limits, how strong posts there use wording, structure and media, and templates drawn from real posts. The agent reads a guide only when it writes for that platform.

## Sharing a learned post pattern

`social-post-writer` can learn a post form from posts you share and keep it in your project's `patterns.md`. The `## Templates` section of each file in `skills/social-post-writer/references/` is the shared copy that every install reads.

To offer a pattern, ask the skill to share it. It exports the entry without its sources and opens an issue on this repo titled `social-post-writer pattern: <entry name>`. An entry must have been seen in 3 posts by 2 authors, or in posts by 2 authors when one of them repeats the form in 5 or more posts with strong results for their following. It carries no link and no line from a post.

A contributed pattern counts as one observation, because its sources stay with the contributor and cannot be checked. It becomes a template once the maintainer or a second contributor has seen the same form, and the counts are then added together. The maintainer's own entries that meet the bar go in directly. Templates added this way give `Seen in` as counts and dates. The older templates cite their posts by link and have not been converted.

## Validation

Behavior cases for fresh-thread checks live in `tests/fixtures/social_post_writer/behavior-cases.json`. Their results and the Xiaohongshu benchmarks are under `.planning/validation/social-post-writer/`.
