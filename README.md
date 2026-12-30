# postsmith

`social-post-writer` is an installable agent skill for Codex, Claude, or any agent runtime. It drafts, revises, or adapts social media posts in your voice for Xiaohongshu (RedNote), Instagram, Pinterest, Reddit and X. It can also proofread or fact-check a post, build an image package, learn post forms from posts you share, and review how your published posts did. Its helper scripts use only the Python 3 standard library.

```text
skills/social-post-writer/
  SKILL.md
  agents/openai.yaml
  scripts/       # post, card, photo and pattern checks
  references/    # per-platform guides and templates, loaded on demand
```

Install the skill by copying or symlinking `skills/social-post-writer` into the `skills/` folder under your agent's skill home. For Codex that is `CODEX_HOME` (normally `~/.codex/skills/`). Restart the agent afterwards so the skill catalog refreshes.

## Usage

```text
Use $social-post-writer to turn these notes into a casual Xiaohongshu post. Ask me questions before drafting.
Use $social-post-writer to proofread this caption only, keeping my slang and rough voice.
Use $social-post-writer to fact-check this post and list sourced corrections without rewriting it.
```

Proofreading and fact-checking run only when requested; either can stand alone or accompany drafting. Preparing a post or image package does not authorize publishing.

## Sharing a learned post pattern

`social-post-writer` can learn a post form from posts you share and keep it in your project's `patterns.md`. The `## Templates` section of each file in `skills/social-post-writer/references/` is the shared copy that every install reads.

To offer a pattern, ask the skill to share it. It exports the entry without its sources and opens an issue titled `social-post-writer pattern: <entry name>`. An entry must have been seen in 3 posts by 2 authors, or in posts by 2 authors when one of them repeats the form in 5 or more posts with strong results for their following. It carries no link and no line from a post.

A contributed pattern counts as one observation, because its sources stay with the contributor and cannot be checked. It becomes a template once the maintainer or a second contributor has seen the same form, and the counts are then added together. The maintainer's own entries that meet the bar go in directly. Templates added this way give `Seen in` as counts and dates. The older templates cite their posts by link and have not been converted.

## Validation

```bash
uv run --with pyyaml python ~/.codex/skills/.system/skill-creator/scripts/quick_validate.py skills/social-post-writer
```

Behavior cases for fresh-thread checks live in `tests/fixtures/social_post_writer/behavior-cases.json`; results and benchmarks are under `.planning/validation/social-post-writer/`.
