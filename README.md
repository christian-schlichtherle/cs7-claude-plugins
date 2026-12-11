# cs7-claude-plugins

A [Claude Code](https://claude.ai/code) plugin marketplace providing two-phase PDCA development, and AI-powered image and video generation using Google's Gemini API.

## Plugins

### pdca

*A new level of Zen.*

Two-phase development, the Deming PDCA cycle with a session boundary in the middle. **Plan** is an interactive session that verifies its assumptions by running commands and produces a self-sufficient plan file. **Do / Check / Act** is a *fresh* session — optionally a different model at a different effort level — that implements that plan unattended under Claude Code's `/goal`.

The plan file is the only interface between the phases, which is why the skill pushes on facts recorded with the command that verified them, acceptance criteria that are runnable commands, and an execution protocol the executing session can follow alone.

**Commands:**

| Command | Purpose |
|---|---|
| `/pdca:plan [model] [effort] [rounds] <goal or plan path>` | Plan interactively, then hand off to an autonomous run |
| `/pdca:execute [plan path]` | Launch or resume that run as a detached background session with Remote Control, or as an Air session inside JetBrains Air |
| `/pdca:review [model] [effort] [rounds] <path…> [reader statement]` | Review any file or directory cold, by a fresh process in the reader's position, until it agrees or the budget is spent |

**Skills:**

| Skill | Trigger | Capabilities |
|---|---|---|
| `plan` | "plan before implementing", "write a plan I can run later", "too big for one session", "hand this off", "PDCA" | Verified-context planning, adversarial review by the executing model, `/goal` condition construction, resumable plan files |
| `execute` | "execute the plan", "launch the plan", "resume the run", "relaunch after the blocked report" | Status-aware launch of the plan's own Handoff command as a fresh `claude --bg` process, or as an Air session inside JetBrains Air, double-launch guard, attach/logs/stop handles, a live checklist of the run |
| `review` | "review this cold", "have a fresh model review it", "adversarial review", "what would a reader who cannot ask me trip over" | The adversarial loop on any deliverable: a cold `claude -p` reviewer in plan mode, a prompt template filled from a lens, a round budget, a machine-readable closing line |

- Before handoff, the plan is reviewed by a fresh `claude -p` at phase 2's model and effort — it sees the plan and the repo and nothing else — looping until both models agree or the round budget runs out, and a plan the executor vetoed is never handed off
- That review is a skill of its own: `/pdca:review [model] [effort] [rounds] <path…>` runs the same loop on a runbook, a spec, a README, an RFC or a whole directory, with the opinions — who is reading, what counts as a blocker — supplied as a lens rather than hardcoded
- The goal condition inlines the acceptance criteria, stays inside the 4000-character cap, is shell-safe, and always carries a blocked-report escape hatch so an impossible check ends the run on a named report rather than on the evaluator giving up
- The handoff command is written into the plan itself, so it survives weeks between the two phases; `/pdca:execute <plan>` runs it as a detached background session with Remote Control on, so you can follow the run from claude.ai or your phone
- The autonomous session opens with a pre-flight gate — that a `/goal` naming its plan is driving it, on the right model, effort and permission mode, on the right branch, with every permission the run needs probed in the shape the run will use it — all confirmed before anything changes; a mismatch is a blocked report in turn 1, not an adaptation
- Every run asks for a Jira ticket in the opening interview; given one, phase 1 treats it as a request rather than a specification and plans against its requirements, and phase 2 closes it out — the finished plan committed, the outcome commented with a link to it in git history — before anything is deleted
- The plan file self-destructs when the work is done

### gemini-media

Generate and edit images and videos directly from Claude Code using Google's Gemini models — commonly known as **Nano Banana** (image generation) and **Gemini Omni** (video generation).

**Skills:**

| Skill | Trigger | Models |
|---|---|---|
| `generate-image` | "generate an image", "edit this image", "refine the image" | Nano Banana 2.1 (default), Nano Banana 3, Nano Banana 2 Lite, Nano Banana Pro, Nano Banana 2, Nano Banana |
| `generate-video` | "generate a video", "animate this image", "edit the video", "extend the video" | Gemini Omni 1.2 Flash |

#### Image Generation

- Text-to-image generation
- Image editing with up to 14 reference images
- Video-to-image (thumbnails, posters) from a YouTube URL or local clip
- Multi-turn conversational editing with session persistence
- Google Search grounding (web and image search) for real-world subjects
- Thinking level chosen by prompt complexity
- Aspect ratios from 1:8 to 8:1, resolutions from 512 to 4K depending on the model

#### Video Generation

- Text-to-video generation with native audio
- Image-to-video animation
- Frame interpolation between two images
- Reference images for character and object consistency (up to 6)
- Conversational editing of the last video
- Video extension, 3-10 seconds per turn up to 30 seconds
- 360p to 4K, 3-15 second clips, 16:9 or 9:16
- Background generation with submission and polling

## Installation

`gemini-media` needs [Claude Code](https://claude.ai/code) v1.0.33+. `pdca` needs
v2.1.287+ — it depends on `/goal`, on `claude --bg` with `--remote-control`, on
`claude agents --json`, and on hooks modules, which show the planning step on the
spinner and arrived in 2.1.287. Add the
marketplace once:

```bash
claude plugin marketplace add christian-schlichtherle/cs7-claude-plugins
```

Then install whichever plugins you want:

```bash
claude plugin install pdca@cs7-claude-plugins
claude plugin install gemini-media@cs7-claude-plugins
```

### pdca

Nothing to configure, but `/goal` needs a trusted workspace with hooks enabled — it is unavailable when `disableAllHooks` or `allowManagedHooksOnly` is set in your settings.

### gemini-media

Needs Python 3.7+ (the scripts use only stdlib, so no `pip install`) and a [Gemini API Key](https://aistudio.google.com/api-keys) from Google's AI Studio:

```bash
export GEMINI_API_KEY='your-key-here'
```

Or create a `.env` file in the directory where you run Claude Code:

```
GEMINI_API_KEY=your-key-here
```

## Usage

### pdca

Start the interactive planning phase, optionally naming the model and effort level you would like for the autonomous phase that follows:

```
/pdca:plan opus high raise the staging cache TTL from five minutes to an hour
```

The Jira ticket is asked for every time, in a pick-an-option question before planning
starts. The model, the effort, the permission mode and the review round budget come
later, just before the first draft: by then the requirements are agreed and the ground
verified, so the session proposes all four from the work you agreed on, says why, and
asks you to confirm — a value given on the command line included. Each turn then
updates a plan file and reports only what changed. When you are satisfied, the plan is reviewed by a fresh session at the executing
model's level; whatever the review changed comes back to you, and only a version
that you, the planning session and the executing model all stand behind gets its
launch command written into it. A review that does not agree leaves the plan a draft
for you to edit, give more rounds, or drop. Then start the execution phase:

```
/pdca:execute 2026-08-27-cache-ttl-plan.md
```

It runs as a background session with Remote Control on, so you can follow it from
claude.ai or your phone, while the session you launched it from keeps a checklist of
its tasks; the same command resumes an interrupted or blocked run.

### gemini-media

The skills activate automatically when you ask Claude Code to generate media:

```
> Generate an image of a steampunk cityscape at sunset in 16:9

> Edit the image — add a dirigible in the sky

> Generate a video of a camera slowly flying through the city
```

The skills handle model selection, prompt optimization, and output management. Generated files are saved to `./generated-images/` and `./generated-videos/` in your working directory and auto-opened on macOS.

## Local Development

To test a plugin locally without installing it from the marketplace:

```bash
claude --plugin-dir ./pdca
claude --plugin-dir ./gemini-media
```

The `gemini-media` scripts also run standalone:

```bash
# Image generation
python3 gemini-media/skills/generate-image/scripts/generate_image.py generate \
  --prompt "a steampunk cityscape" \
  --output-dir "./generated-images"

# Video generation
python3 gemini-media/skills/generate-video/scripts/generate_video.py generate \
  --prompt "a camera flies through a steampunk city" \
  --output-dir "./generated-videos"
```

## License

MIT
