# pdca Plugin

Two-phase development harness for Claude Code: plan interactively, execute
autonomously.

*A new level of Zen.*

## The idea

This is the Deming PDCA cycle with a session boundary in the middle.

| Phase | Session | What happens |
|-------|---------|--------------|
| **Plan** — the planning phase | interactive, with you | Explore, verify every assumption by running commands, and iterate on a plan file until you say proceed |
| **Do / Check / Act** — the execution phase | fresh, unattended | A new `claude` process checks it is the session the plan was written for, executes the plan under `/goal`, and cannot stop until an evaluator agrees the work is done |

The plan file is the entire interface between them. Phase 2 has no memory of your
conversation — so the plan has to be good enough that nobody needs to babysit it.

## Usage

```
/pdca:plan opus high raise the staging cache TTL from five minutes to an hour
```

The leading `opus high` names the model and effort level you would like for the
*second* phase, and a number after them the review loop's round budget. All three are
optional, and none is final. Just before the first draft is written, the session
proposes the executor — model, effort and permission mode — and the round budget,
says why, and asks you to confirm in a short interview of pick-an-option questions;
a value you gave comes back to you there, beside its own pick when that differs.
That is as late as it can be, because how much the plan must spell out depends on who
will be reading it. It is also as late as it should be: by then you and the session
have settled the requirements and it has verified the ground — including what `auto`
does with every command the plan will prescribe — so the proposal rests on the work
you agreed on rather than on one line of intent.

A single question before planning starts asks for a Jira ticket, every time — a key,
a URL, or "none". A spec is the other kind of input: hand it over on the command line —
`/pdca:plan opus high docs/specs/cache-ttl.md` — or as a URL, or paste it. Ticket and
spec are both **requirements sources**, and given either, the session reads it before
it plans anything and puts its requirements to you as one list: this one is in scope,
this one looks like a separate ticket, this acceptance criterion is not testable as
written — here is what I propose instead. A source is a request, not a contract, even
one titled "specification": the plan is allowed to come out different from it, and
usually does in the non-functional half — the named mechanism, the suggested library,
the split into phases, the performance number someone wrote down before anything was
verified. Phase 1 is where things get verified, so those get challenged with evidence.
Every decision is yours; not the source's author's and not the model's. What you
decide goes into the plan as a requirements table naming every source, including the
requirements you dropped, so the execution phase does not helpfully implement
them behind your back.

That review is available on its own, for anything a reader has to act on without
being able to ask you:

```
/pdca:review sonnet xhigh docs/runbook.md for an operator following it at 3am
```

Same loop, same isolation: a fresh process reads the file and the repository cold and
comes back with blockers or agreement, round after round until it agrees or the budget
— `/pdca:review sonnet xhigh 5 docs/` — is spent. What is being reviewed and who is
reading it are the two things it needs; leave any of the model, the effort, the budget
or the reader off and it asks. A runbook, a spec, a README, an RFC, a whole directory.
Not a plan file — those go through `/pdca:plan`, which owns the exit.

Planning then proceeds interactively. Each turn updates `<date>-<slug>-plan.md` — at
the repository root, never tucked under `docs/` — and reports only what changed; you
read the file when you want the whole picture. When you say proceed, the plan is
handed to a fresh `claude -p` process running at phase 2's model and effort — which
sees the plan and the repository and nothing else — and asked whether it could
execute it unattended.
Its verdict is one word: VETOED, with at least one blocker to fix, after which it is
asked again, up to the round budget you chose, ten by default; or AGREED, possibly
with nits, which are applied
without another round. If the review changed the plan, the changes come back to you
before anything else happens — your proceed
was given to a version the review has since rewritten. Afterthoughts at that point
reopen the iteration, and a materially changed plan goes through review again. The
two loops alternate until a single version of the plan is one that all three parties
stand behind: you, the planning session, and the model that will execute it. If the
budget runs out first, both positions are put to you and the plan stays a draft — you
edit it, which starts a fresh round on what you wrote, or you raise the budget, or you
stop. A plan the executor vetoed is never handed off. Only then
does the session write the launch command into the plan, print it, and commit the
plan:

```bash
claude --model opus --effort high --permission-mode auto --remote-control 2026-08-27-cache-ttl-plan '/goal Execute the plan at …'
```

You do not paste that. `/pdca:execute <plan>` — from any session, the planning one
included — runs it as a detached background process and hands you the id for
`claude attach`, `claude logs` and `claude stop`. The session comes up with Remote
Control on and named after the plan, so you can follow it from claude.ai or the mobile
app while it runs — read along, send it a message, stop it with `/goal clear` —
without being at the machine it runs on; only the machine has to stay up. While it
runs, the session you launched from keeps a checklist of the plan's tasks — the
pre-flight gate, each task, the Closeout — ticked as the run ticks the plan's boxes,
and says when the run finishes or blocks; the execution session keeps the same list for
whoever attaches or follows over Remote Control. Closing the launching session ends
only its view, never the run.

Inside JetBrains Air, `/pdca:execute` starts the run as an Air session instead, with
the same model, effort and goal. It appears in the Agent Sessions view, where you can
switch to it like to any other session, and it starts once you open it there. This
route needs the plan's permission mode to be your default mode and the work to live
in the project Air has open, and it falls back to the background process otherwise.
Remote Control is off in an Air session unless you enable it for all sessions;
`/remote-control` in the session turns it on. The command
stays in the plan for a human to run by hand in the work repository's directory, where
the terminal then has to stay open. Either way the execution phase begins with a
pre-flight check. Before it changes anything,
it confirms a `/goal` naming this plan is what is driving it — a launch that lost
the prefix runs with no evaluator guarding its completion, so it can stop half-done
and nobody notices — that it is running on the model, effort level and permission
mode the plan was written for, that every permission the run needs is actually
granted — each command it will run and each tool it will call, probed in the shape
the run will use, and the rights behind them, a passwordless sudo, a cluster role, a
live token — and that it
is in the right repository on the right branch. If any of that is wrong it writes
a `.BLOCKED.md` naming the mismatch and stops immediately, rather than producing
plausible-looking work on the wrong model and going wrong somewhere nobody is
watching.

Past the gate, it ticks off tasks in the plan file and commits the work as it goes, a
task or a coherent slice per commit, so you can watch progress in the checklist, the
file or the log — and an interrupted run resumes from where it stopped. When every acceptance
check passes, it commits the plan's final state on its own — the preservation commit, the record of the run: every ticked box, every decision
the session made alone — and then removes the plan in a separate follow-up commit, so
the record stays the last commit in which the file exists.

If the plan names a ticket, one thing happens between those two commits. The
preservation commit is pushed, and a comment goes up on the ticket linking to the plan
**at that commit**, plus the outcome: what was done, the commits, each acceptance check
with its result, and which ticket requirements this run deliberately did not cover. Jira
cannot hold the file itself (no attachment upload, no way to link it from the issue), so
git holds the artifact and the ticket holds the URL. If the commit, the push or the
comment cannot be made, the plan stays where it is and the run stops with a blocked
report — nothing is deleted before its replacement exists at an address that resolves.

The plan is always committed — at handoff by the planning session, in its final state
by the execution session. Git is a requirement of this plugin, not an option, and the
planning session checks for a repository before it writes anything. The work goes on
the branch you planned on; if you want it on a new branch, say so, and the planning
session creates it at handoff so the plan lands there. The execution session never
creates branches.

The closeout commits and comments, and does nothing else: it will not transition your
ticket, reassign it, or edit its fields. And it happens without asking — naming the
ticket at the start was the decision, and neither phase brings it back to you.

If a check turns out to be impossible, it writes a `.BLOCKED.md` report next to the
plan, commits the two together, and stops, rather than retrying forever. The report
lists the working tree it leaves behind, and its frontmatter carries `next: relaunch`
or `next: reopen` plus the plan it belongs to; the plan, for as long as the report
exists, carries a `blocked_report` pointing back at it. The two files name each other,
so neither a reader nor a session has to reconstruct one path from the other's
filename. It is a message, not the record: whichever session picks the plan up
next — a relaunch's pre-flight or a reopen — folds it into the plan's Run Log and
deletes it, along with the key that named it, so a finished run never leaves one
behind. And a leftover report cannot
end a relaunch early, because the goal only accepts a report written in that session.

## The plan file

Every plan opens with YAML frontmatter — the file's data, rendered by GitHub as a
table at the top — and the prose sections follow. The frontmatter says which plugin
version wrote the plan and when, which model, effort and permission mode it was
planned with and which it was written for, which sources it was planned from, which
ticket in which tracker it closes out, where the file lives, its `status`, and — while
a run is blocked — the report that says why. Its keys are in alphabetical order, nested
ones too, so two plans differ only where they mean to. The status is the one piece of
state the file carries, and it is moved by whichever phase moves the plan:

```mermaid
stateDiagram-v2
    direction LR
    state "handed-off" as handed_off
    [*] --> drafting : /pdca:plan
    drafting --> drafting : delta reports, review rounds
    drafting --> handed_off : proceed, review AGREED, Handoff written
    handed_off --> drafting : reopened and re-verified
    handed_off --> executing : launched, pre-flight passed
    handed_off --> blocked : launched, pre-flight failed
    executing --> done : criteria re-run, closeout, deletion
    executing --> blocked : a check cannot pass
    executing --> drafting : reopened, run abandoned
    blocked --> drafting : reopened after triage
    blocked --> executing : relaunched, report consumed
    done --> [*]
```

`done` is written immediately before the preservation commit, so the permalinked final
state of a ticketed plan says so; the file is then deleted. A plan found on disk with
any other status says exactly what to do with it — see "Coming back to a plan later".

## The three loops

The harness is three loops in total. The planning session nests the first two: you
drive the outer one, and it exits only when you *say* proceed — never by inference,
and never in the same turn as the first draft; the adversarial reviewer
drives the inner one, which is the `review` skill behind `/pdca:review`, run with the
plan skill's own `executor-lens.md` so that it reads as the model about to execute
the plan. A plan reaches the handoff only when a single version of it is
one that all three parties stand behind at once — you, the planning session, and the
model that will execute it. There is no exception: a review that will not converge
puts both positions to you and leaves the plan a draft. You settle it by editing the
plan, which the next cold round then judges; by raising the budget; or by stopping. The third loop is `/goal` itself: in the execution session,
an evaluator judges the goal condition after every turn and blocks stopping until it
holds — or until the session proves it cannot, in the blocked report.

```mermaid
flowchart TD
    subgraph Outer["Outer loop — you decide when planning is done"]
        Draft["Write / update<br>the plan file"] --> Delta["Report the delta"]
        Delta --> Happy{"You say<br>proceed?"}
        Happy -- "answers, changes,<br>afterthoughts" --> Draft
    end

    subgraph Inner["Inner loop — adversarial review (the review skill)"]
        Reviewer["Fresh claude -p at phase 2's<br>model and effort, read-only"] --> Verdict{"Verdict?"}
        Verdict -- "VETOED:<br>fix the blockers" --> Reviewer
    end

    Start(["/pdca:plan"]) --> Interview["Ask for the ticket"]
    Interview --> Sources["Read the sources —<br>ticket, spec — and settle<br>every requirement"]
    Sources --> Explore["Explore and verify"]
    Explore --> Executor["Propose, then confirm:<br>model, effort, permission mode,<br>review round budget"]
    Executor --> Draft

    Happy -- "proceed — version not<br>yet cleared by review" --> Reviewer
    Happy -- "proceed — version already<br>cleared by review" --> Handoff
    Verdict -- "budget spent,<br>no convergence" --> Settle["Both positions<br>put to you"]
    Settle -- "you edit the plan,<br>or raise the budget" --> Draft
    Verdict -- "AGREED —<br>plan unchanged" --> Handoff["Handoff: commit decision,<br>goal condition, launch command"]
    Verdict -- "AGREED — but the review<br>changed the plan" --> Delta
    Handoff -. "afterthought that<br>changes the plan" .-> Draft

    subgraph Goal["Third loop — the fresh /goal session"]
        Gate["Pre-flight gate: this plan's /goal<br>drives the session; right model, effort<br>and permission mode; every permission;<br>right repo and branch;<br>plan preconditions still hold"] --> Work["Work the tasks, run the<br>acceptance checks, close out<br>the ticket, remove the plan"]
        Work --> Eval{"Evaluator:<br>condition holds?"}
        Eval -- "not yet" --> Work
    end

    Handoff -. "/pdca:execute,<br>maybe weeks later" .-> Gate
    Gate -- "any check fails" --> Blocked(["Blocked report written —<br>the evaluator accepts it<br>as terminal; run ends"])
    Work -. "a check can<br>never pass" .-> Blocked
    Eval -- "holds" --> Done(["Session ends: work committed,<br>ticket closed out, plan file gone"])
```

Only an AGREED on a plan the review did not touch exits straight to the handoff — that
version is exactly the one you already said proceed on. Any other path puts the plan back in
front of someone before it can leave the nest. The third loop then has exactly two
exits: the condition holds, or the blocked report says why it never can — and the
evaluator accepting that report as terminal is what lets the session stop.

## Coming back to a plan later

The gap between the two phases can be weeks, so the handoff command is never only
terminal output. It is written into the plan's own `## Handoff` section before being
printed, and the plan is committed, so the command survives in the file, in the diff,
and in `git log`.

If the plan has been sitting a while, reopen it rather than pasting the old command:

```
/pdca:plan 2026-08-27-cache-ttl-plan.md
```

The session reads the plan's `status` and acts on it rather than guessing from the
file's age. `drafting` continues where planning stopped. `handed-off` re-verifies:
because every fact in the plan's Verified Context is recorded with the command that
established it, that is cheap — the session re-runs them, re-reads the ticket and any
spec, tells you what has drifted since, brings the plan back to true — and a branch
made for it up to date with its base — takes it back through the review, and reprints
a fresh handoff. `blocked` reads the blocked report first, folds it into the Run Log,
deletes it, and then does the same. `executing` means a run is under way or was
interrupted, and the session asks before touching anything — relaunching with
`/pdca:execute` resumes the run from its ticked boxes; reopening abandons it.

And if a stale plan gets executed anyway, the execution session is told to check the
Verified Context against reality before it starts, and to stop with a blocked report
if the ground has moved.

## Launching a plan from its path

`/goal 2026-08-27-cache-ttl-plan.md` on its own runs — `/goal` takes any text as its
condition — but nothing checks the result independently, however self-sufficient the
plan is, and the reason is the evaluator. It is Claude Code's small fast model, it
reads only the condition text and the transcript, and it calls no tools — so it cannot
open the file to find the criteria, and the plan deletes itself before the last
judgement anyway. All it can judge is whether the transcript says the plan was
executed, so the run stops when the session believes it is done, not when the criteria
are shown to hold. The full condition inlines the acceptance criteria so the evaluator
holds them independently of the session it is judging, and can reject an early "done".

What gets that independent check is running the plan's own Handoff command, and
`/pdca:execute` does that:

```
/pdca:execute 2026-08-27-cache-ttl-plan.md
```

It reads the plan's `status` and acts on it — `handed-off` launches; `executing`, or
`blocked` with a report whose `next` is `relaunch`, resumes; `drafting` and
`next: reopen` send you to `/pdca:plan` — refuses to launch while a run is already
live in the repository, checks that the Handoff block is one `claude` command naming
this plan, and starts it with `claude --bg`, so the process is detached from your
terminal and you get an id back, plus the claude.ai link once Remote Control has
connected. It runs whatever the block says, including the `cd` form when the work
lives in another repository — which is fine, because the plan is a file you reviewed
and had reviewed.

The launch is always a new process, never work done in the session you type the
command into. Nothing inside a session can set a `/goal` — a command body that says
`/goal …` is just text to the model — and that session is not the one the plan was
written for anyway. The `execute` skill spells this out. If the plan has been sitting,
reopen it first; the launcher tells you how old the plan is and how far the branch has
moved since, but the freshness check is the reopen's job, not its own.

A finished run leaves its background session alive and idle; `claude agents` lists
them and `claude rm <id>` removes one.

For a session you started by hand with the right flags, the Handoff section also
carries a short form — one `/goal` line naming the plan, its protocol and the escape
hatch, but not the criteria. It is the fallback, and the plan says what it gives up.

## Watching phase 1 progress

Phase 2 shows its progress natively — `/goal` has a built-in `◎` indicator. Phase 1
shows its progress on the spinner instead. The planning session maintains a one-line
status file at `~/.cache/claude-pdca/<session-id>.status` — the current step by name
(`verify`, `iterate`, `review 2/10`, `handoff`, …), updated at every step transition
and review round, deleted when planning ends — and the plugin's hooks module adds it
to the spinner while a turn runs:

```
✻ Swirling… · ◎ pdca review 2/10 (5s · ↓ 212 tokens)
```

A standalone `/pdca:review` shows its rounds the same way. The module only reads the
file, so every other session's spinner is untouched. Plugins gained hooks modules in
Claude Code 2.1.287, the plugin's minimum version. The spinner shows in the terminal
and the desktop app; it is off where `disableAllHooks`, `allowManagedHooksOnly` or an
organization policy turns hooks modules off.

The spinner is gone between turns — while a planning question waits for your answer,
say. To see the step there too, add a segment like this to the script your
`statusLine` setting names:

```bash
# after: input=$(cat)
sid=$(echo "$input" | jq -r '.session_id // empty')
pdca_file="$HOME/.cache/claude-pdca/$sid.status"
if [ -n "$sid" ] && [ -f "$pdca_file" ]; then
  printf ' | PDCA %s' "$(head -c 120 "$pdca_file" | tr -d '[:cntrl:]')"
fi
```

No `refreshInterval` is needed: the status line re-runs on every assistant message,
which is exactly when the step changes. Without either, the file is still written and
is harmless — one tiny line per session, swept automatically after seven days.

## Requirements

A git repository. The plan is committed at handoff and its final state is committed
again, on its own, before it is removed — git history is the run record — and the
planning session stops before writing anything if the working directory is not a
repository. A new branch for the work is made only if you ask for one, by the planning
session at handoff; the execution session never creates branches.

`python3` on `PATH`. The review loop assembles its reviewer prompt with it, and the
planning session uses it to resolve the executor's model alias to the literal ID the
pre-flight gate compares; without it, planning cannot reach a handoff. `/pdca:execute`
uses it to read `claude agents --json` while it watches a run; without it, the watch
cannot notice a run whose process ended without finishing or blocking.

`/goal` needs a trusted workspace and working hooks — it is unavailable when
`disableAllHooks` or `allowManagedHooksOnly` is set.

Remote Control, which the execution session always starts with, needs a claude.ai
subscription login. With an API key, Bedrock or Vertex the session still starts and
does the work — it says at startup that Remote Control could not connect, and runs
unwatched. The planning session checks `claude auth status` and tells you which case
you are in.

The ticket side is optional and degrades cleanly. Reading a ticket needs an Atlassian
MCP server, a CLI, or you pasting it. The closeout needs a comment channel — the MCP
server is enough — plus a repository whose web host has a permalink form the planning
session can work out and prove by handing you a URL to click. If there is no comment
channel it tells you before the handoff and asks which fallback you want: supply an API
token, or keep the preservation commit and drop the comment. If there is no remote at
all, the comment carries the commit SHA and a `git show` line instead of a link. What it
will not do is promise a link the execution session cannot deliver.
