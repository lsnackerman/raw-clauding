# Edge cases — session capture under non-standard conditions

*Read this when something's off: compaction boundaries, forked transcripts, context-limit hits, hard kills, or Cursor sessions. Normal flow is `/sync`; this is when `/sync` isn't enough.*

---

## Compacted sessions (context reset mid-session)

The JSONL file keeps everything, pre-compaction AND post-compaction. **All compactions within the same Claude Code session stay in the same JSONL.** You don't need to hunt for a different file after compaction.

> **One exception: the desktop app can fork a conversation into a new session id.** `/sync` follows that chain and builds one LOG → § Forked transcripts, below.

**Compaction ≠ session end.** The JSONL on disk is append-only. Working memory resets, but the session file keeps growing. Don't let compaction trick you into premature extraction. Wait until the session is truly ending.

Extraction includes system continuation summaries (~200 lines each). These summaries start with:

```
> This session is being continued from a previous conversation that ran out of context
```

**Keep the compaction summaries.** They're a free structured retrospective (chronological analysis, errors/fixes, all user messages, pending tasks). Different lens on the same material. Useful for quick re-entry.

### Mark each boundary in the session file

**`/sync` does this itself.** The extractor recognizes the app's summary rows and writes each one under a heading, `### ⟲ Context compacted here: summary N of M`, with a line saying the quoted text is the app's summary, not something either of you said. It also keeps the note the app leaves when its safety classifier stops a reply (`*(app note)*`). The template below is for a LOG you assemble by hand (a context-limit hit, a foreign session), where the script can't help. Keep a hand-assembled log above the bare `## LOG` line, or in a file `/sync` doesn't manage: the next sync replaces everything below that line.

```
<!-- COMPACTION BOUNDARY: Context compacted here. Summary below, then Session N LOG. -->

## COMPACTION SUMMARY [N]

{summary content}

## LOG — Session N (post-compaction)
```

**Multiple compactions**: Number them sequentially. First compaction = COMPACTION SUMMARY (no number), second = COMPACTION SUMMARY 2, etc. LOGs follow the same: LOG, LOG — Session 2, LOG — Session 3.

### Arriving post-compaction (orientation checklist)

If you're a fresh instance after compaction, check the session file state before doing other work:

1. Does a session file exist for this session ID? (Check `Core/sessions/` for the date + ID)
2. If yes, is it complete? Read the end of the file. If it cuts off mid-conversation or the last LOG section is short/empty, it's incomplete.
3. If incomplete, run `/sync` to refresh. The script handles incremental capture idempotently, and marks each compaction boundary itself.
4. Don't assume the previous instance captured everything. Compaction often interrupts mid-wrap.

### If wrap already completed pre-compaction

The session file exists and looks "done", but it stops where the wrap ran. Run `/sync`: the compaction summary and everything after it land in the LOG, the summary under a `### ⟲ Context compacted here` heading. The summary is the bridge between what the previous instance lived and what you can see, and the script captures it whole. Then add what happened since to the RECAP and to `THREADS.md`, if next-you would act on it.

---

## Forked transcripts (one app window, two or more session ids)

*`/sync` handles this itself. Read this when it prints one of the lines below.*

**What the app does.** The desktop app sometimes continues one conversation in a NEW transcript with a new session id. Seen so far: when it rewinds after its safety classifier stops a reply, and when a message is interrupted and sent again. The new file opens with copies of the old transcript's rows (same row `uuid`), then its own. After a compaction the copy can be only the summary and what followed it, so the new transcript alone can lack the whole early conversation. The extractor follows the chain back and writes one LOG for the window. The session file's YAML records it: `session_id:` is the newest transcript, and `continues: [oldest, ..., nearest]` lists the earlier ones.

**What `/sync` printed, and what to do.**

| It printed | What happened | What to do |
|---|---|---|
| `Followed the fork chain: A -> B` | The chain was merged into one LOG. The old transcript's own ending (the attempt the app moved on from) sits just above the `### ⑂ Transcript forked here` heading. | Nothing. Check that the LOG's first line is the window's first message. |
| `The app forked A into B; the file's session_id now follows the newest transcript` | The window's existing file caught up. It keeps its name. | Don't create a second file for the new id. |
| `⚠️ … still carries its own LOG …` | Two files hold one window: a second file was made under the new id (a `/wrap` after the fork, say), and the earlier file's LOG is now duplicated. | Run the `--stub` command it prints. The earlier file keeps its YAML and RECAP, gains `continued_in:`, and its LOG becomes a link. |
| `✗ More than one session file records this session_id` (or `… records the transcript this one continues`) | Two files carry the same id, and nothing was synced. Either a second file was made for a session that already had one (a wrap on a later day, or after a fork), or one is a copy a file-syncing service made (`name 2.md`). | Decide which file is the session's (usually the older one, which holds the LOG), move what you wrote in the other into it, and run the command the message prints with that file's path. With a service's copy, compare the two first: the copy can be the one holding the newer text. Then remove the other file once nothing in it is needed, or make it a pointer if `/sync` prints a `--stub` command for it. While two files still record the same id, a plain `/sync` stops here. |
| `Note: Concurrent fork: …` | The older transcript was still being written when the new one began, so it is a branch and not a hand-over. It was not followed. | Nothing, if the older transcript has its own session file; two files is right. If it has none, give it one, or the early conversation is saved nowhere: `python3 Core/skills/sync/extract-session.py <older-id> Core/sessions/{date}-{first segment}.md`. |
| `Note: This transcript opens on rows copied from an older one, but no older transcript holding them is in the folder` | The app forked the conversation, and the earlier transcript is no longer in the project's folder (Claude Code deletes them after 30 days by default). | Nothing can be recovered by `/sync`. The LOG starts where this transcript does; say so in the RECAP. |
| `Not refreshing …` | This run would replace a merged LOG with less. Either an earlier transcript the file records is gone or no longer reads as the parent, or the file records a chain and you passed an id other than its own or a newer one that continues it. | Restore the transcript, or run the extractor directly with the override (the `/sync` wrapper doesn't pass it on): `python3 Core/skills/sync/extract-session.py --allow-shorter-chain Core/sessions/FILE.md`. It first copies the file as it was to `<file>.replaced`. Claude Code deletes transcripts after 30 days by default, so a merged LOG can be the only copy of the early conversation. |
| `… is a pointer: this session continues in …` | You synced a file that was stubbed. | Sync the file it names. |

The `--stub` command refuses when the earlier file's id is not in the newer file's `continues`, and when any line of the earlier LOG or of its transcript is missing from the newer file. `--force` overrides the missing-lines check only. Nothing here renames or deletes a file.

**How the parent is found.** From the copied rows: the comment block above `find_parent` in `extract-session.py` gives the three signals. Newer versions of the app also write a `derived-from` header row whose `via: fork` entry names the parent (most such rows say `via: launch` and are not forks). The extractor doesn't read that row, and where we have seen a fork entry, the two agreed.

**Census.** `python3 Core/skills/sync/extract-session.py --forks` lists every transcript in the project that looks like a fork and what it resolves to. Rerun it after an app update: if the app changes how it writes copies, a fork you know happened won't be on the list.

**What we don't know yet.**

- Whether the app keeps writing copies this way. The gate rests on a copied row being older than the new transcript's first own row.
- What else makes a fork. Claude Code documents `/branch`, `/fork` and `--fork-session`, which copy a conversation under a new id on purpose; none has been tried against this. Content alone can't tell a window continuing from a separate window that copied the same rows, and the rule bets on the first. A copy whose original keeps running is the "Concurrent fork" case above, and that test has not fired on a real transcript.
- A fork whose first copied row is under 2 seconds older than the new transcript looks like an ordinary session and goes unfollowed.
- Native Windows. This was built and tested on macOS and has not been run on Windows.

---

## Context limit hit (couldn't compact or extract)

When a conversation hits the hard context limit and continues as a new conversation, that creates a *new* JSONL. The old one (with all the rich work) is still on disk.

- If a session hits 0% context and dies without `/wrap` or extraction, capture what you can manually by copying from terminal into the session file as `## LOG — Session 1`
- Next instance: read the manual capture, backfill YAML + RECAP, then point the extraction script at the old JSONL to recover the full record:

```bash
python3 Core/skills/sync/extract-session.py /path/to/original.jsonl
```

- Append as `## LOG — Session 2` for the continuation conversation
- Same pattern as compacted sessions but across instance boundaries instead of compaction boundaries

---

## Hard kill (crash, OS update, terminal closed, power loss)

**The JSONL survives.** No compaction summary, no partial capture, nothing in the session file, just a dead session and a JSONL that held everything.

**Recovery workflow**:

1. Find the JSONL by creation timestamp (`stat` with `st_birthtime`, not just `ls -lt` which shows modification order)
2. Extract via the script
3. Create session file with YAML + RECAP + LOG — standard workflow

**Finding the right JSONL**: When multiple sessions were running at kill time, `ls -lt` shows them all. Use a small Python snippet to check `st_birthtime` and match to the timeframe you remember. The human may need to tell the AI roughly when the session started.

This is the safeguard: your computer can crash and nothing is lost. The fear resolves in minutes.

---

## Targeting a foreign session (which JSONL to recover)

The sections above assume you already know *which* dead session you're after. When you're recovering from a **different** session (a concurrent or unrelated one, not the dead session's direct successor), finding the right JSONL is the hard part, and creation-timestamp + "roughly when did it start" isn't always enough (sometimes you don't remember the timeframe, and sessions running at the same time share modification times).

**Find it by content, not by time.** Grep the JSONLs for something distinctive from the session (an unusual term, a specific name, a coined word):

```bash
grep -li "distinctive-term" ~/.claude/projects/{project-slug}/*.jsonl
```

Same verify-by-content move `/wrap` uses to confirm its own session, just pointed at a foreign one. The one precondition: you remember *some* distinctive content. If you don't, fall back to creation-timestamp + timeframe.

**⚠ The decoy trap — the session that DID the work is not the session ASKING about it.** A topic-grep returns the session you want *and* any session that merely *talks about* it, including a "help me recover the session about X" conversation whose opening line describes X in the very words you're grepping. The grep alone can't tell them apart. **Disambiguate by did-the-work vs asks-about-it:** the real one is long and *contains* the work (the tool calls, the back-and-forth); the decoy is short and only *references* it. Check each candidate's length and last few messages before you extract. Trusting the grep plus most-recent alone can confidently recover the wrong session.

**A session wraps itself best.** Cross-session recovery is a backstop, not an equal. The dead session's own next instance recovers it well; an unrelated session recovering it cold can faithfully route the *files* it already saved to disk, but carries the *partnership texture* (both voices, the open threads) most thinly. So if the dead session can still be revived, let it wrap itself, and recover from outside only when it's genuinely gone.

---

## Assembly verification (critical)

**Use the script output directly. NEVER hand-write or rewrite from memory or context.** The extraction exists so AI doesn't have to reconstruct the conversation. If you find yourself typing out exchanges instead of pasting extraction output, stop. That's the compression instinct sneaking in through a different door.

- **Append verbatim. Do not reformat, strip tags, or "clean up."** The raw extraction IS the session.
- Loss during assembly defeats the entire purpose of auto-extraction. The script gets everything; don't lose it in the copy.
- **Known failure mode**: AI reads the extraction output, then writes a "summary version" instead of using the actual output. This drops links, full text, exact phrasing, and other texture. The fix: pipe the script output directly into the file using shell commands. Don't intermediate through AI's context.
- **`[tools: ...]` lines**: When AI responds with only tool calls (no text), the extraction shows `[tools: Read, Grep, Bash]` etc. This is thinking-via-doing, AI's deliberation through action rather than words. Keep them.

---

## Sub-agent capture — reports go in the log; transcripts don't (and by design)

When a session spawns sub-agents (the Agent tool, a `/explore` fan-out), **`/sync` writes each report an agent hands back into the LOG**, where it arrived, under `### ⌁ Agent report: {what the agent was launched to do}`, and prints how many it wrote (`SKILL.md` § The format, "Sub-agents' reports go in, as delivered").

**What "as delivered" means.**

- It is the app's delivered text. Tags the app neutralized are left as they arrived, and some reports open with the app's own bracketed note saying it did so.
- Above roughly 50 KB the app hands back a 2 KB preview and a file path in place of the report. The block's first line says so, and the path it names (under the session's `tool-results/` folder) held the full text.
- A report you'll cite later is still worth saving to its own file.

**How a report reaches the main session's JSONL depends on the app's version.** Since Claude Code 2.1.272 (September 2026) a report is handed back on a row of its own carrying `origin.kind: peer` and `origin.handback`: a `user` row marked `isMeta`, or a `queued_command` attachment. That row had three shapes between September and November 2026, which is why the sync prints a count. Earlier versions of this script dropped both kinds of row, so a session file they wrote has none of its agents' reports (`SKILL.md` says how to read them). Before 2.1.272 the app put an agent's result inside a `<task-notification>` message. One that arrived as its own turn is in the LOG, as a quoted turn. One that arrived while the AI was mid-turn never was, and neither was the result of an agent the AI waited for, which came back as the tool call's own result.

| `/sync` printed | What it means | What to do |
|---|---|---|
| `Agent reports: 5 in the LOG as report blocks (6 agents launched)` | Five reports were written, and six agents were launched. The numbers needn't match: an agent still running has no report yet, and one that was sent a follow-up reports again, so the first number can be the larger one too. | Nothing, unless an agent that finished has no report. Then read the next row. |
| `Agent reports: 0 in the LOG …`, then `None arrived as a hand-back` | Agents were launched and no report came back as a hand-back. | If the agents are still running, sync again later. An agent that failed has no report. If the transcript is from before 2.1.272, see the paragraph above. Otherwise the app has probably changed how it delivers a report again: compare `_agent_report` in `extract-session.py` with a hand-back row in the transcript. |
| No `Agent reports` line | The session launched no agents and received no reports. | Nothing. |

**What we don't know yet.** Whether every report belongs in a LOG whole. Today each one goes in, so a session that sends forty agents to convert forty files carries all forty returns, and its LOG can grow more than tenfold. That keeps the one thing nothing else keeps. It can also put work product that already lives in files into the record of a conversation. If it gets in your way, the place to change it is the `agent_report` branch of `format_as_log` in `extract-session.py`.

**Full agent transcripts are a separate, non-captured thing**, and deliberately so. Each agent's step-by-step transcript (briefing prompt + every tool call + final text; note **`thinking` blocks are stored empty or reduced to a short summary**, so it's the *exploration path + output*, not the agent's inner monologue) lives at:

```
~/.claude/projects/{slug}/{session-id}/subagents/agent-{agent-id}.jsonl   (+ .meta.json — agentType, description)
```

These **survive a hard kill** (persistent project dir, not the ephemeral scratchpad) but get cleaned eventually, so they're a **manual, time-limited forensic reach**, not part of standard capture.

**Not archiving them by default is the right call, not a gap.** The return value IS the designed artifact (`Core/rules/sub-agents.md` § Completion contracts — the return text is the completion signal, and reflection gets baked into the deliverable); the transcript is raw exploration the agent already *distilled into* its return. Inlining eight transcripts would drown the both-voices LOG and hoard raw material the report already holds. Reach for a `subagents/agent-{id}.jsonl` only in the rare forensic case, when an agent returned something thin or wrong and you need to see *what it read* to understand why.

---

## Cursor sessions (supported via extraction)

The extraction script handles Cursor agent transcripts natively. Same script, auto-detects the format.

**Cursor JSONL location:**

```
~/.cursor/projects/{your-project-slug}/agent-transcripts/{session-id}/{session-id}.jsonl
```

**Usage:**

```bash
python3 Core/skills/sync/extract-session.py ~/.cursor/projects/{slug}/agent-transcripts/{id}/{id}.jsonl
```

### Key differences from Claude Code format

- Uses `role` field instead of `type`
- Cursor flattens thinking and speaking into a single text block with no structural markers. The script preserves everything as-is, with no attempt to split thinking from speaking. The reader distinguishes.
- Tool calls (`type: tool_use`) are extracted as `[tools: ...]` annotations, same as Claude Code. This makes the exploration path visible and reveals when tools are conspicuously *absent* (e.g., a 42K text block with no Write call = content generated but never written to file).
- User messages wrapped in `<user_query>` tags (stripped automatically)
- System tags (open files, reminders, etc.) stripped automatically
- Cursor tool names differ from Claude Code: `Shell` (not `Bash`), `StrReplace` (not `Edit`), `Read`/`Write`/`Grep`/`Glob` same. The annotation function handles both.

**YAML frontmatter for Cursor sessions:** Add `source: cursor` to distinguish from Claude Code sessions.

### Thinking/speaking interleaving (Cursor sessions)

Cursor flattens thinking and speaking into a single text block. The pattern is **interleaved, not sequential**. Thinking paragraphs appear within speaking blocks and vice versa, not just "speaking then thinking." A single message might go: speaking → speaking → thinking → speaking → thinking → speaking. No structural marker separates them; the boundary is just `\n\n` between paragraphs.

Auto-splitting is not viable. Heuristic approaches fail because:

- "Let me read..." could be speaking (telling the user) or thinking (planning)
- "This is really touching" is thinking but has no distinguishing signal
- Near-duplicate content appears where thinking and speaking cover the same ground in slightly different registers; the duplication IS a signal, but it's not mechanically reliable

**Manual cleanup (optional, for archival quality)**: Scan assistant messages for thinking-register paragraphs ("The user wants...", "I need to...", "Looking at the...") and wrap in `<details>` blocks. Not required for most captures. The LOG is readable as-is, and the interleaving is texture.

**When this changes**: If Cursor adds `type: thinking` content blocks (like Claude Code's API supports), the script can split and reorder automatically. Check the JSONL structure periodically. Once it's there, update `_extract_cursor()` to handle it and this manual step goes away.

### Forensic viewing (when you need the full picture)

The extraction script shows text + tool annotations but strips tool inputs/outputs. For deep investigation (failed writes, timeout analysis, tool call contents), read the raw JSONL directly:

```bash
python3 -c "
import json
with open('path/to/session.jsonl') as f:
    for i, line in enumerate(f):
        d = json.loads(line)
        role = d.get('role')
        content = d.get('message',{}).get('content',[])
        if isinstance(content, list):
            types = []
            for item in content:
                t = item.get('type','?')
                if t == 'text': types.append(f'text({len(item.get(\"text\",\"\"))})')
                elif t == 'tool_use': types.append(f'{item.get(\"name\",\"?\")}')
                else: types.append(t)
            print(f'Line {i}: {role} | {\" + \".join(types)}')
"
```

This maps every JSONL line's content blocks (text lengths, tool names, the full archaeology). Use when the extraction LOG has suspicious gaps or you need to understand exactly what tool calls were attempted.

---

## Related

- **Skill surface + foundation + architecture**: `SKILL.md` — invocation, philosophy, mechanics
