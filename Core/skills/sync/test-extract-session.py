#!/usr/bin/env python3
"""
File-shape tests for extract-session.py and sync-session.sh. Run them before and
after ANY change to either script.

    python3 Core/skills/sync/test-extract-session.py                 # tests the sibling scripts
    python3 Core/skills/sync/test-extract-session.py path/to/extract-session.py

Everything runs in a throwaway temp folder with a fake home folder. The transcripts
and session files are made up here: none of yours is read or touched.

Why it exists: a fix to /sync's duplicate-LOG bug once introduced two worse ones,
found only by a cold read. A new file had no session_id, so a later refresh could
silently swap in a different session; and a '## LOG' line inside the conversation
hijacked the header. Each test below is a file shape the scripts can meet. Add a
case whenever you find a new shape.

What a pass does NOT mean: that /sync is verified. This is a regression guard for
the shapes already found, and it can't find the next one, because it was built from
its authors' idea of what could break. Most of the shapes came from cold reads.
After a change of any size, get one again (/fresh-eyes) and run this.

Where it has run: macOS, on Python 3.9 and 3.13. Not yet on Linux or Windows. The
wrapper tests (T22, T27, T27b) need bash and say so when they are skipped.
"""
import json, os, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_SRC = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, 'extract-session.py')
SYNC_SH = os.path.join(os.path.dirname(SCRIPT_SRC), 'sync-session.sh')
BASH = shutil.which('bash')
# realpath: on macOS the temp dir is /var/... but the process sees /private/var/...,
# and the project-folder match is by exact path, so the unresolved path finds nothing.
S = os.path.realpath(tempfile.mkdtemp(prefix='sync-test-'))
HOME = os.path.join(S, 'home'); PROJ = os.path.join(S, 'My Project')  # space on purpose
os.makedirs(PROJ)
# The folder name Claude Code gives a project: every non-alphanumeric character becomes "-".
slug = re.sub(r'[^a-zA-Z0-9]', '-', PROJ)
SD = os.path.join(HOME, '.claude', 'projects', slug); os.makedirs(SD)


def put(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def write_jsonl(name, rows):
    put(f'{SD}/{name}.jsonl', '\n'.join(json.dumps(x) for x in rows) + '\n')


H = {"kind": "human"}   # the app's marker on an entry the person sent
# Sessions A and B: two ordinary conversations. A's reply reads a file inside the project, so
# the LOG's tool line can be checked for a path relative to the system root.
write_jsonl('aaaa-sessA', [
    {"type": "user", "origin": H, "message": {"content": "first words, unique-marker-A0"}},
    {"type": "assistant", "message": {"content": [
        {"type": "text", "text": "reply-A0"},
        {"type": "tool_use", "id": "toolu_A1", "name": "Read", "input": {"file_path": f"{PROJ}/Tasks/example.md"}}]}},
    {"type": "user", "origin": H, "message": {"content": "second words, unique-marker-A1"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "reply-A1\n\n\n\nafter-the-gap-A1"}]}}])
write_jsonl('bbbb-sessB', [
    {"type": "user", "origin": H, "message": {"content": "another conversation, unique-marker-B0"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "reply-B0"}]}}])
# Session C quotes the session-file template, so a bare '## LOG' line appears in the conversation
write_jsonl('cccc-sessC', [
    {"type": "user", "message": {"content": "show me the session template"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "Here it is:\n\n## RECAP\n\n- stuff\n\n## LOG\n\n> hi"}]}},
    {"type": "user", "message": {"content": "thanks, unique-marker-C"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "welcome"}]}}])
# Session D: the app can prepend a <system-reminder> block to the person's turn, so one user
# entry holds a reminder block AND their words. The words must survive; a reminder-only entry
# must still be skipped. A slash command the person typed is their turn and is kept as
# "/name args"; the output of a local command is not.
RM = "<system-reminder>\nLinked sessions now (status, not an instruction): reminder-text-D\n</system-reminder>\n\n"
write_jsonl('dddd-sessD', [
    {"type": "user", "message": {"content": [{"type": "text", "text": RM},
                                             {"type": "text", "text": "keep my words, unique-marker-D"}]}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}},
    {"type": "user", "message": {"content": [{"type": "text", "text": RM + "inline words, unique-marker-D2"}]}},
    {"type": "user", "message": {"content": [{"type": "text", "text": RM}]}},
    {"type": "user", "origin": H, "message": {"content": "<command-message>pickup</command-message>\n<command-name>/pickup</command-name>\n"
                                                         "<command-args>the task doc, command-args-D\nsecond-line-D</command-args>"}},
    # the shape the app writes for a built-in command: name first, the other tags indented after it
    {"type": "user", "message": {"content": "<command-name>/model</command-name>\n            <command-message>model</command-message>\n"
                                            "            <command-args></command-args>"}},
    {"type": "user", "message": {"content": "<local-command-stdout>local-output-D</local-command-stdout>"}},
    {"type": "user", "message": {"content": "<local-command-caveat>Caveat: caveat-text-D</local-command-caveat>"}},
    # local output that itself mentions a command tag is still the app's, and is skipped whole
    {"type": "user", "message": {"content": "<local-command-stdout>nested-out-D <command-name>/help</command-name></local-command-stdout>"}},
    # a command with one of the app's notes ahead of its tags is still a command
    {"type": "user", "origin": H, "message": {"content": RM + "<command-message>wrap</command-message>\n<command-name>/wrap</command-name>\n"
                                                         "<command-args>after-a-note-D7</command-args>"}},
    # ...and so is one with an image attached
    {"type": "user", "origin": H, "message": {"content": [
        {"type": "text", "text": "<command-message>floor</command-message>\n<command-name>/floor</command-name>\n<command-args>with-image-D8</command-args>"},
        {"type": "image", "source": {}}]}},
    # A message that only QUOTES those tags is someone's words, not a command: mid-sentence...
    {"type": "user", "origin": H, "message": {"content": "I typed <command-name>/add</command-name> earlier and then "
                                                         "prose-around-D3 <local-command-stdout>quoted-out-D3</local-command-stdout>"}},
    {"type": "user", "origin": H, "message": {"content": "the output was <local-command-stdout>quoted-out-D4</local-command-stdout>, prose-around-D4"}},
    # ...or with the quoted tag first.
    {"type": "user", "origin": H, "message": {"content": "<command-name>/add</command-name> is what I typed, prose-around-D5"}},
    {"type": "user", "origin": H, "message": {"content": "<local-command-stdout>quoted-out-D6</local-command-stdout> came back, prose-around-D6"}},
    {"type": "user", "message": {"content": [{"type": "text", "text": RM + "<side-sessions-event>app-event-D</side-sessions-event>"}]}},
    # an agent's notice arriving as its own entry (older versions of the app put the result in it): kept
    {"type": "user", "message": {"content": "<task-notification><result>agent-result-D</result></task-notification>"}}])
# Session E: a message sent while the AI is mid-turn is stored as an `attachment` of type
# `queued_command`, not as a user entry. Only origin.kind == 'human' is the person; agent
# notices (task-notification) and other sessions (peer) ride the same queue.
def qc(prompt, kind, mode='prompt'):
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": prompt,
            "commandMode": mode, "origin": {"kind": kind} if kind else None}}
write_jsonl('eeee-sessE', [
    {"type": "user", "message": {"content": "start, unique-marker-E0"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "working on it"}]}},
    qc("mid-turn words, unique-marker-E1", "human"),
    qc([{"type": "image", "source": {}}, {"type": "text", "text": "with a screenshot, unique-marker-E2"}], "human"),
    qc("<task-notification>agent-done-E</task-notification>", "task-notification", "task-notification"),
    qc("message from another session, peer-marker-E", "peer"),
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "done, after-marker-E"}]}}])
# Session F: the person's-messages counter. Entries the app marks origin.kind 'human' are
# counted on their own, apart from the text filter, so a filter that drops someone's words
# shows up as a mismatch. The third entry stands in for a future bug: marked human, nothing kept.
write_jsonl('ffff-sessF', [
    {"type": "user", "origin": H, "message": {"content": [{"type": "text", "text": "hello, unique-marker-F"}]}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}},
    {"type": "user", "origin": H, "message": {"content": [{"type": "image", "source": {}}]}},
    {"type": "user", "origin": H, "message": {"content": [{"type": "text", "text": RM}]}},
    dict(qc("mid-turn, unique-marker-F2", "human"))])
# Session G: the app writes a context summary at each compaction (isCompactSummary, no origin).
# Nobody said it, so the LOG must label it, number it, and keep its text whole, even when the
# summary quotes a tag the filters strip. A reply the safety classifier stopped leaves an
# isMeta note; that one is kept (labeled), while other isMeta rows stay dropped.
SUM1 = ("This session is being continued from a previous conversation.\n\nSummary one quotes "
        "<command-name>/wrap</command-name> and <system-reminder>quoted-reminder-G</system-reminder> "
        "unique-marker-G1")
write_jsonl('gggg-sessG', [
    {"type": "user", "origin": H, "message": {"content": "first words, unique-marker-G0"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "reply-G0"}]}},
    {"type": "user", "isCompactSummary": True, "message": {"content": SUM1}},
    {"type": "user", "origin": H, "message": {"content": "after the seam, unique-marker-G3"}},
    {"type": "user", "isMeta": True, "refusedMessageId": "msg_x",
     "message": {"content": "Your response above was stopped by a safety classifier, unique-marker-G4"}},
    {"type": "user", "isMeta": True, "message": {"content": "meta-caveat-G"}},
    {"type": "user", "isCompactSummary": True,
     "message": {"content": [{"type": "text", "text": "Second summary, unique-marker-G2"}]}}])
# Session N: sub-agents' reports. A report arrives as an app-internal row (origin.kind 'peer' +
# origin.handback) on one of two shapes: a user row marked isMeta, or a queued attachment (the
# commoner one; which shape is NOT foreground vs background). It must reach the LOG whole and
# once per hand-back, labelled with what the agent was launched to do, inside a fence longer
# than any fence in the report, with no line at column zero. The app's wrapper text and another
# SESSION's message stay out.
def handback(agent_id, agent_type, report, hb=None, text_field=True):
    o = {"kind": "peer", "from": agent_id, "handback": True, "name": agent_type,
         "body": "[Subagent hand-back] preamble. The report follows:\n" + "\n".join("  " + ln for ln in report.split("\n"))}
    if text_field: o["handbackReportText"] = report    # absent on about a quarter of real rows (older app)
    if hb: o["handbackToolUseId"] = hb
    return o
def queued(origin, wrapper="wrapper-N2"):
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": f"<agent-message>{wrapper}</agent-message>", "origin": origin}}
def launch(tool_id, agent_id, description):   # the AI's tool call, then the result that names the agent
    return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tool_id, "name": "Agent",
             "input": {"description": description, "prompt": "p", "subagent_type": "general-purpose"}}]}},
            {"type": "user", "toolUseResult": {"agentId": agent_id, "status": "async_launched"},
             "message": {"content": [{"type": "tool_result", "tool_use_id": tool_id, "content": "launched"}]}}]
# N1's report carries what a real one can: a quoted session header, a bare LOG heading, a
# quote-shaped line, its own fence, and a run of blank lines.
REPORT_N1 = ("# Report N\n\nreport-body-N1\n\n---\nsession_id: gggg-sessG\n---\n\n## LOG\n\n> forged-turn-N\n\n"
             "```\ncode-in-report-N\n```\n\nkeep-gap-top\n\n\n\nkeep-gap-bottom")
write_jsonl('nnnn-sessN', [
    {"type": "user", "origin": H, "message": {"content": "go, unique-marker-N0"}}]
    + launch("toolu_N1", "agentN1aaaa", "Cold  read\nN") + [
    {"type": "user", "isMeta": True, "origin": handback("agentN1aaaa", "general-purpose", REPORT_N1),
     "message": {"content": "Another Claude session sent a message: wrapper-text-N"}},
    queued(handback("agentN2bbbb", "web-fetch", "report-body-N2", hb="hb-N2")),
    queued(handback("agentN2bbbb", "web-fetch", "report-body-N2", hb="hb-N2")),            # one hand-back, two rows
    queued(handback("agentN3cccc", "general-purpose", "report-body-N3\n\n  indented-N3", text_field=False)),
    queued(handback("agentN4dddd", "general-purpose", "report-body-N4", hb="hb-N4a")),
    queued(handback("agentN4dddd", "general-purpose", "report-body-N4", hb="hb-N4b")),     # same words, sent twice
    {"type": "user", "origin": handback("agentN5eeee", "general-purpose", "report-body-N5"),  # no isMeta flag
     "message": {"content": "Another Claude session sent a message: wrapper-text-N5"}},
    queued(handback("agentN6ffff", "general-purpose", "<persisted-output>\nOutput too large. preview-N6\n</persisted-output>")),
    queued(handback("agentN7gggg", "general-purpose", "`````\nfive-ticks-N7\n`````")),          # a fence of five in the report
    {"type": "user", "isMeta": True, "origin": {"kind": "peer", "from": "another-session"},
     "message": {"content": "peer-session-message-N"}},
    # An ordinary tool call that carries a description (Bash does) and gets a result: not a launch.
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "reply-N1"},
     {"type": "tool_use", "id": "toolu_N9", "name": "Bash", "input": {"command": "ls", "description": "List files"}}]}},
    {"type": "user", "toolUseResult": {"stdout": "x", "stderr": ""},
     "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_N9", "content": "x"}]}}])
# Session O: an agent was launched and nothing came back (it is still running, or the app has
# changed how it delivers a report). The sync must say so, not stay quiet.
write_jsonl('oooo-sessO', [
    {"type": "user", "origin": H, "message": {"content": "go, unique-marker-O0"}}]
    + launch("toolu_O1", "agentO1aaaa", "Never reports"))
# Session P: shapes nobody has seen from the app yet. A tool call whose input isn't an object,
# a hand-back whose names aren't text, and a message holding control characters. None may stop
# a sync, and the message must come through as it was written.
ODD = "odd words \x00REPORT0\x00 unique-marker-P0"
write_jsonl('pppp-sessP', [
    {"type": "user", "origin": H, "message": {"content": ODD}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_P1", "name": "Odd", "input": "a string"}]}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": ["not", "text"], "name": "Odd", "input": {"description": "d"}}]}},
    {"type": "user", "toolUseResult": {"agentId": ["not", "text"]},
     "message": {"content": [{"type": "tool_result", "tool_use_id": ["not", "text"], "content": "x"}]}},
    queued(dict(handback(12345, 678, "report-body-P1"), handbackToolUseId=9)),
    queued(handback("agentP2aaaa", "two  word\ntype", "report-body-P2"))])

# Forked transcripts. When the app forks a conversation it writes a NEW transcript seeded with
# copies of the old one's rows: same row `uuid`, `sessionId` rewritten, header rows
# (custom-title, agent-name) ahead of the copy, and the first row of the file's own life (a
# queue-operation) stamped AFTER the copied rows' original times. Shapes below are modeled on
# real pairs.
def U(sid, uuid, parent, ts, text, human=False):
    d = {"type": "user", "uuid": uuid, "parentUuid": parent, "timestamp": ts, "sessionId": sid,
         "message": {"role": "user", "content": text}}
    if human:
        d["origin"] = {"kind": "human"}
    return d


def A_(sid, uuid, parent, ts, text):
    return {"type": "assistant", "uuid": uuid, "parentUuid": parent, "timestamp": ts, "sessionId": sid,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def SUMMARY(sid, uuid, parent, ts, text):
    return {"type": "user", "uuid": uuid, "parentUuid": parent, "timestamp": ts, "sessionId": sid,
            "isCompactSummary": True, "message": {"role": "user", "content": text}}


def QO(sid, ts):  # the first row of a transcript's own life
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": ts, "sessionId": sid, "content": "x"}


def HEAD(sid):  # what a seeded transcript carries ahead of the copy
    return [{"type": "custom-title", "customTitle": "t", "sessionId": sid},
            {"type": "agent-name", "agentName": "t", "sessionId": sid}]


def copy_as(rows, sid):  # the app's copy: identical rows, sessionId rewritten
    return [dict(r, sessionId=sid) for r in rows]


D1, D2, D3 = '2026-10-29T', '2026-10-30T', '2026-10-31T'
# H -> I: a parent with a compaction, forked after its last turn; the parent kept going for a bit
# (an abandoned tail). The child lacks the early history and opens on the compaction summary,
# with the preserved reply AFTER it (the app re-links the chain; in H's file it sits before it).
hs = 'hhhh-sessH'
HP = [QO(hs, D1 + '19:25:31.000Z'),
      U(hs, 'h1', None, D1 + '19:25:31.500Z', 'first words, unique-marker-H1', True),
      A_(hs, 'h2', 'h1', D1 + '19:26:00.000Z', 'reply-H2'),
      U(hs, 'h3', 'h2', D1 + '20:00:00.000Z', 'second words, unique-marker-H3', True),
      A_(hs, 'h4', 'h3', D1 + '20:01:00.000Z', 'second reply, unique-marker-H4'),
      A_(hs, 'h5', 'h4', D1 + '20:02:00.000Z', 'preserved reply, unique-marker-H5'),
      SUMMARY(hs, 'hS', 'h5', D1 + '21:46:53.000Z', 'Summary of the earlier work, unique-marker-HS'),
      U(hs, 'h6', 'hS', D2 + '16:19:26.000Z', 'after compaction, unique-marker-H6', True),
      A_(hs, 'h7', 'h6', D2 + '16:20:00.000Z', 'reply-H7'),
      A_(hs, 'h8', 'h7', D2 + '16:26:32.000Z', 'last before fork, unique-marker-H8'),
      U(hs, 'ht1', 'h8', D2 + '16:33:00.000Z', 'abandoned branch question, unique-marker-HT1', True),
      A_(hs, 'ht2', 'ht1', D2 + '16:33:10.000Z', 'abandoned branch answer, unique-marker-HT2')]
write_jsonl('hhhh-sessH', HP)
is_ = 'iiii-sessI'
by = {r['uuid']: r for r in HP if r.get('uuid')}
write_jsonl('iiii-sessI', HEAD(is_) + [QO(is_, D2 + '16:39:46.000Z')]
            + copy_as([by['hS'], by['h5'], by['h6'], by['h7'], by['h8']], is_) + [
    U(is_, 'i1', 'h8', D2 + '16:39:46.500Z', 'back again, unique-marker-I1', True),
    A_(is_, 'i2', 'i1', D2 + '16:40:00.000Z', 'reply, unique-marker-I2')])

# J -> K -> L: a chain of three, no compaction. Each fork copies everything so far.
js, ks, ls_ = 'jjjj-sessJ', 'kkkk-sessK', 'llll-sessL'
J = [QO(js, D1 + '09:00:00.000Z'),
     U(js, 'j1', None, D1 + '09:00:00.500Z', 'j first, unique-marker-J1', True),
     A_(js, 'j2', 'j1', D1 + '09:01:00.000Z', 'unique-marker-J2'),
     U(js, 'j3', 'j2', D1 + '09:02:00.000Z', 'j second, unique-marker-J3', True),
     A_(js, 'j4', 'j3', D1 + '09:03:00.000Z', 'unique-marker-J4')]
write_jsonl('jjjj-sessJ', J)
K = HEAD(ks) + [QO(ks, D2 + '09:00:00.000Z')] + copy_as(J[1:], ks) + [
    U(ks, 'k1', 'j4', D2 + '09:00:01.000Z', 'k first, unique-marker-K1', True),
    A_(ks, 'k2', 'k1', D2 + '09:01:00.000Z', 'unique-marker-K2'),
    U(ks, 'k3', 'k2', D2 + '09:02:00.000Z', 'k second, unique-marker-K3', True),
    A_(ks, 'k4', 'k3', D2 + '09:03:00.000Z', 'unique-marker-K4')]
write_jsonl('kkkk-sessK', K)
write_jsonl('llll-sessL', HEAD(ls_) + [QO(ls_, D3 + '09:00:00.000Z')] + copy_as(J[1:], ls_) + copy_as(K[-4:], ls_) + [
    U(ls_, 'l1', 'k4', D3 + '09:00:01.000Z', 'l first, unique-marker-L1', True),
    A_(ls_, 'l2', 'l1', D3 + '09:01:00.000Z', 'unique-marker-L2')])
# X: a copy of Z born 1 s after Z's first row. Under the 2 s gate this is indistinguishable from
# an ordinary session (in one real record the widest ordinary gap was 0.49 s and the narrowest
# fork gap 1,220 s).
zs, xs = 'yyyy-sessZ', 'xxxx-sessX'
Z = [QO(zs, D1 + '15:00:00.000Z'),
     U(zs, 'z1', None, D1 + '15:00:00.500Z', 'z first, unique-marker-Z1', True),
     A_(zs, 'z2', 'z1', D1 + '15:01:00.000Z', 'unique-marker-Z2')]
write_jsonl('yyyy-sessZ', Z)
write_jsonl('xxxx-sessX', HEAD(xs) + [QO(xs, D1 + '15:00:01.500Z')] + copy_as(Z[1:], xs) + [
    U(xs, 'x1', 'z2', D1 + '15:01:30.000Z', 'quick fork, unique-marker-X1', True)])

# R -> S1 -> S2: rewinds to one fork point. After a refused reply the app rewinds to the same row
# again and again: each attempt copies the same rows and ends within seconds, and the app's own
# record chains them (each child's parent is the PREVIOUS attempt, not the root). Content alone
# looks like a fan (S1 and S2 hold the same rows); the order of their lives is what makes it a
# chain.
rs, s1, s2 = 'rrrr-sessR', 'ssss-sessS1', 'tttt-sessS2'
R = [QO(rs, D1 + '10:00:00.000Z'),
     U(rs, 'r1', None, D1 + '10:00:00.500Z', 'r first, unique-marker-R1', True),
     A_(rs, 'r2', 'r1', D1 + '10:01:00.000Z', 'unique-marker-R2'),
     U(rs, 'r3', 'r2', D1 + '10:02:00.000Z', 'r second, unique-marker-R3', True),
     A_(rs, 'r4', 'r3', D1 + '10:03:00.000Z', 'unique-marker-R4'),
     U(rs, 'rt1', 'r4', D1 + '10:04:00.000Z', 'root tail, unique-marker-RT', True),
     A_(rs, 'rt2', 'rt1', D1 + '10:05:00.000Z', 'unique-marker-Rtail-reply')]
write_jsonl('rrrr-sessR', R)
write_jsonl('ssss-sessS1', HEAD(s1) + [QO(s1, D2 + '10:00:00.000Z')] + copy_as(R[1:5], s1) + [
    U(s1, 'sa1', 'r4', D2 + '10:00:01.000Z', 'retry one, unique-marker-S1', True),
    A_(s1, 'sa2', 'sa1', D2 + '10:01:00.000Z', 'unique-marker-Sone-reply')])
write_jsonl('tttt-sessS2', HEAD(s2) + [QO(s2, D3 + '10:00:00.000Z')] + copy_as(R[1:5], s2) + [
    U(s2, 'sb1', 'r4', D3 + '10:00:01.000Z', 'retry two, unique-marker-S2', True),
    A_(s2, 'sb2', 'sb1', D3 + '10:01:00.000Z', 'unique-marker-Stwo-reply')])

# W -> V: a child born while its parent was still being written to (W has a row AFTER V began).
# That is a live branch, not a hand-over; following it would put W's ongoing life ahead of V.
ws, vs = 'wwww-sessW', 'vvvv-sessV'
W = [QO(ws, D1 + '13:00:00.000Z'),
     U(ws, 'w1', None, D1 + '13:00:00.500Z', 'w first, unique-marker-W1', True),
     A_(ws, 'w2', 'w1', D1 + '13:01:00.000Z', 'unique-marker-W2'),
     A_(ws, 'w3', 'w2', D1 + '13:02:00.000Z', 'unique-marker-W3'),
     U(ws, 'w4', 'w3', D2 + '13:30:00.000Z', 'still going, unique-marker-W4', True)]
write_jsonl('wwww-sessW', W)
write_jsonl('vvvv-sessV', HEAD(vs) + [QO(vs, D2 + '13:10:00.000Z')] + copy_as(W[1:4], vs) + [
    U(vs, 'v1', 'w3', D2 + '13:10:01.000Z', 'branch, unique-marker-V1', True),
    A_(vs, 'v2', 'v1', D2 + '13:11:00.000Z', 'unique-marker-V2')])

# Q -> U: a single child that copied the root from its very start (no compaction). The ROOT's
# rows all sit inside the child, so the direction of the link has to come from age.
qs, us = 'qqqq-sessQ', 'uuuu-sessU'
Q = [QO(qs, D1 + '11:00:00.000Z'),
     U(qs, 'q1', None, D1 + '11:00:00.500Z', 'q first, unique-marker-Q1', True),
     A_(qs, 'q2', 'q1', D1 + '11:01:00.000Z', 'unique-marker-Q2'),
     U(qs, 'qt1', 'q2', D1 + '11:02:00.000Z', 'q tail, unique-marker-QT', True),
     A_(qs, 'qt2', 'qt1', D1 + '11:03:00.000Z', 'unique-marker-Qtail-reply')]
write_jsonl('qqqq-sessQ', Q)
write_jsonl('uuuu-sessU', HEAD(us) + [QO(us, D2 + '11:00:00.000Z')] + copy_as(Q[1:3], us) + [
    U(us, 'u1', 'q2', D2 + '11:00:01.000Z', 'u after fork, unique-marker-U1', True),
    A_(us, 'u2', 'u1', D2 + '11:01:00.000Z', 'unique-marker-U2')])

# The extractor is run from where a wired system reaches it (.claude/skills/ is a link to
# Core/skills/), three folders below the system root, which is how it works out tool paths.
os.makedirs(f'{PROJ}/.claude/skills/sync')
shutil.copy(SCRIPT_SRC, f'{PROJ}/.claude/skills/sync/extract-session.py')


def touch(name, t): os.utime(f'{SD}/{name}.jsonl', (t, t))


def env_for(current=None, **extra):
    # HOME for macOS and Linux, USERPROFILE for Windows: both point at the fake home folder.
    env = dict(os.environ, HOME=HOME, USERPROFILE=HOME, **extra); env.pop('CLAUDE_CODE_SESSION_ID', None)
    if current:
        env['CLAUDE_CODE_SESSION_ID'] = current
    return env


def run(*args, current=None):
    r = subprocess.run([sys.executable, '.claude/skills/sync/extract-session.py', *args],
                       cwd=PROJ, env=env_for(current), capture_output=True, text=True, encoding='utf-8')
    return r.stdout, r.stderr, r.returncode


def wrapper(current, *args):
    # Run from outside the system (the wrapper finds its own root), with the Python that is
    # running this test, so a run under 3.9 tests the wrapper's extract under 3.9 too.
    return subprocess.run([BASH, f'{PROJ}/Core/skills/sync/sync-session.sh', *args], cwd=S,
                          env=env_for(current, PYTHON=sys.executable), capture_output=True, text=True, encoding='utf-8')


def extract(sid): return run(sid)[0].rstrip('\n')


def read_abs(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def read(p): return read_abs(f'{PROJ}/{p}')
def write(p, text): put(f'{PROJ}/{p}', text)


def log_of(p):
    t = read(p)
    i = 7 if t.startswith('## LOG\n') else t.index('\n## LOG\n') + len('\n## LOG\n')
    return t[i:].rstrip('\n')


results, skipped = [], []
def check(name, cond, detail=''): results.append((name, bool(cond), detail))


def safe(name, fn):
    try:
        fn()
    except Exception as ex:  # a crash is a failure, not a stopped run
        results.append((name, False, f'{type(ex).__name__}: {ex}'))


now = time.time()
touch('aaaa-sessA', now - 300); touch('bbbb-sessB', now - 200); touch('cccc-sessC', now - 400)
for other in os.listdir(SD):   # every other fixture is older, so "most recent" is A or B
    if other[:4] not in ('aaaa', 'bbbb', 'cccc'):
        os.utime(f'{SD}/{other}', (now - 900, now - 900))


def t1():
    o, e, c = run('sessions/t1.md', current='aaaa-sessA'); a = read('sessions/t1.md')
    o, e, c2 = run('sessions/t1.md', current='aaaa-sessA')
    check('T1 creates missing folder + file', c == 0 and c2 == 0)
    check('T1 records session_id', 'session_id: aaaa-sessA' in a)
    check('T1 rerun identical', read('sessions/t1.md') == a)
    check('T1 LOG == that session', log_of('sessions/t1.md') == extract('aaaa-sessA'))
    check('T1 a tool call shows its path relative to the system root', '[tools: Read Tasks/example.md]' in a,
          [ln for ln in a.splitlines() if ln.startswith('[tools:')])
    check('T1 a run of blank lines in a turn becomes one blank line', 'reply-A1\n\nafter-the-gap-A1' in a)


def t2():  # a newer session appears; no env var; must NOT swap
    touch('bbbb-sessB', now + 100)
    o, e, c = run('sessions/t1.md')
    check('T2 no silent swap to a newer session', log_of('sessions/t1.md') == extract('aaaa-sessA'),
          (e.strip().splitlines() or [''])[0])


def t3():  # bare '## LOG' inside the conversation
    run('sessions/t3.md', current='cccc-sessC'); a = read('sessions/t3.md')
    run('sessions/t3.md', current='cccc-sessC'); run('sessions/t3.md')
    t = read('sessions/t3.md')
    check('T3 rerun identical (x2)', t == a)
    check('T3 conversation appears once', t.count('unique-marker-C') == 1)


def t4():  # RECAP quoting '## LOG' in a code block, then the real header
    write('sessions/t4.md', '---\nsession_id: aaaa-sessA\n---\n\n## RECAP\n\n```markdown\n## LOG\n```\n\nmore recap after\n\n## LOG\n\nold\n')
    run('sessions/t4.md'); a = read('sessions/t4.md'); run('sessions/t4.md')
    check('T4 RECAP after a fenced ## LOG kept', 'more recap after' in read('sessions/t4.md'))
    check('T4 old LOG replaced, rerun identical',
          'old\n' not in read('sessions/t4.md').split('more recap after')[-1][:20] and read('sessions/t4.md') == a)


def t5():  # the session template: YAML without session_id, empty-ish LOG
    write('sessions/t5.md', '---\ndate: 2026-04-01\ntags: [x]\n---\n\n## RECAP\n\n- keep5\n\n---\n\n## LOG\n\nold\n')
    run('sessions/t5.md', current='cccc-sessC'); a = read('sessions/t5.md')
    run('sessions/t5.md')  # env unset: must use the pinned session
    check('T5 pins session_id into existing YAML', 'session_id: cccc-sessC' in a and 'date: 2026-04-01' in a)
    check('T5 later refresh stays pinned, identical', read('sessions/t5.md') == a and 'keep5' in a)


def t6():  # no YAML, no LOG
    write('sessions/t6.md', '## RECAP\n\n- keep6\n')
    run('sessions/t6.md', current='cccc-sessC'); a = read('sessions/t6.md')
    run('sessions/t6.md', current='cccc-sessC')
    check('T6 adds YAML + LOG, keeps RECAP, identical on rerun',
          a.startswith('---\nsession_id: cccc-sessC') and 'keep6' in a and read('sessions/t6.md') == a
          and a.count('unique-marker-C') == 1)


def t7():  # no env, new file: guess, announce, record
    o, e, c = run('sessions/t7.md')
    check('T7 guess announced + recorded', 'a guess' in e and 'session_id: bbbb-sessB' in read('sessions/t7.md'))


def t8():
    o, e, c = run('aaaa-sessA', 'sessions/t8.md')
    check('T8 explicit session id', 'session_id: aaaa-sessA' in read('sessions/t8.md') and c == 0)


def t9():  # stdout mode; env pointing at a session not in this project falls back
    o, e, c = run(current='zzzz-missing')
    check('T9 stdout works, unknown env falls back', c == 0 and 'a guess' in e and o.strip())


def t10():  # a person's words sharing an entry with an app-added <system-reminder>; typed commands
    o, e, c = run('dddd-sessD')
    check('T10 words kept beside a system-reminder block', 'unique-marker-D' in o)
    check('T10 words kept after an inline system-reminder', 'unique-marker-D2' in o)
    check('T10 reminder text itself dropped', 'reminder-text-D' not in o)
    check("T10 a slash command the person typed is kept as their turn, name and arguments, second line and all",
          '> /pickup the task doc, command-args-D\n> second-line-D\n' in o + '\n', [ln for ln in o.splitlines() if 'pickup' in ln])
    check('T10 a command with no arguments is kept as its name', '> /model\n' in o + '\n')
    check("T10 the command's own tags stay out", '<command-args>' not in o and '<command-message>' not in o and '> pickup' not in o)
    check("T10 a local command's output and its caveat are skipped", 'local-output-D' not in o and 'caveat-text-D' not in o)
    check('T10 local output that mentions a command tag is skipped whole, not read as a command',
          'nested-out-D' not in o and '> /help' not in o)
    check("T10 a command with an app note ahead of its tags is still a command, and the note stays out",
          '> /wrap after-a-note-D7\n' in o + '\n' and o.count('reminder-text-D') == 0)
    check('T10 a command with an image attached is still a command', '> /floor with-image-D8\n' in o + '\n',
          [ln for ln in o.splitlines() if 'D8' in ln])
    check('T10 a message that opens with a quoted command tag is kept whole',
          '> <command-name>/add</command-name> is what I typed, prose-around-D5\n' in o + '\n')
    check("T10 a message that opens with a quoted piece of a command's output is kept whole",
          '> <local-command-stdout>quoted-out-D6</local-command-stdout> came back, prose-around-D6\n' in o + '\n')
    check('T10 a message that only quotes the command tags is kept whole',
          '> I typed <command-name>/add</command-name> earlier and then prose-around-D3 '
          '<local-command-stdout>quoted-out-D3</local-command-stdout>\n' in o + '\n',
          [ln for ln in o.splitlines() if 'D3' in ln or ln == '> /add'])
    check("T10 a message that quotes a command's output mid-sentence is kept whole",
          '> the output was <local-command-stdout>quoted-out-D4</local-command-stdout>, prose-around-D4\n' in o + '\n')
    check("T10 the three typed commands and the four messages quoting tags all count as the person's messages",
          'Your messages: 7 of 7 in the LOG' in e, e.strip().splitlines()[-1:])
    check('T10 app event (side-sessions-event) skipped', 'app-event-D' not in o)
    check('T10 agent notice (task-notification entry) still captured', 'agent-result-D' in o)


def t11():  # messages sent while the AI is mid-turn
    o = extract('eeee-sessE')
    check('T11 mid-turn message captured', 'unique-marker-E1' in o)
    check('T11 mid-turn message lands in order', 0 <= o.find('working on it') < o.find('unique-marker-E1') < o.find('after-marker-E'))
    check('T11 mid-turn text beside an image captured', 'unique-marker-E2' in o)
    check('T11 agent notices and peer messages on the queue not captured', 'agent-done-E' not in o and 'peer-marker-E' not in o)


def t12():  # the counter: the person's messages in the transcript vs in the LOG
    o, e, c = run('ffff-sessF')
    check('T12 image-only message kept as [image]', '[image]' in o)
    check('T12 counter reports 3 of 4', 'Your messages: 3 of 4 in the LOG' in e, e.strip().splitlines()[-1:])
    check('T12 a mismatch is flagged loudly', 'NOT in the LOG' in e)
    o2, e2, c2 = run('eeee-sessE')  # two human mid-turn messages, both captured
    check('T12 a match prints the count, no warning', 'Your messages: 2 of 2 in the LOG' in e2 and 'NOT in the LOG' not in e2,
          e2.strip().splitlines()[-1:])
    o3, e3, c3 = run('cccc-sessC')  # no origin markers at all: say nothing rather than guess
    check('T12 transcript without markers: no count', 'Your messages' not in e3)


def t13():  # compaction summaries and the classifier-stop note
    o, e, c = run('gggg-sessG')
    check('T13 summaries labeled and numbered', 'summary 1 of 2' in o and 'summary 2 of 2' in o)
    check('T13 label sits before its summary text', 0 <= o.find('summary 1 of 2') < o.find('unique-marker-G1'))
    check('T13 summary kept whole, quoted tags and all',
          'quoted-reminder-G' in o and '<command-name>/wrap</command-name>' in o)
    check('T13 list-form summary captured', 'unique-marker-G2' in o)
    check('T13 order preserved around the seams',
          0 <= o.find('unique-marker-G0') < o.find('summary 1 of 2') < o.find('unique-marker-G3') < o.find('summary 2 of 2'))
    check('T13 classifier-stop note kept and labeled', 'unique-marker-G4' in o and '(app note)' in o)
    check('T13 other isMeta rows still dropped', 'meta-caveat-G' not in o)
    check('T13 your-messages counter ignores summaries', 'Your messages: 2 of 2 in the LOG' in e,
          e.strip().splitlines()[-1:])
    run('sessions/t13.md', current='gggg-sessG'); a = read('sessions/t13.md')
    run('sessions/t13.md', current='gggg-sessG')
    check('T13 rerun identical', read('sessions/t13.md') == a)


def once(o, marks):  # {marker: count} for any marker not exactly once
    return {m: o.count(f'unique-marker-{m}') for m in marks if o.count(f'unique-marker-{m}') != 1}


def in_order(o, *needles):
    pos = [o.find(n) for n in needles]
    return all(p >= 0 for p in pos) and pos == sorted(pos)


def t14():  # a fork after a compaction: one LOG from the real beginning, nothing twice
    o, e, c = run('iiii-sessI')
    marks = ['H1', 'H3', 'H4', 'HS', 'H5', 'H6', 'H8', 'HT1', 'HT2', 'I1', 'I2']
    check('T14 child LOG carries the parent\'s early history, every row once', not once(o, marks) and c == 0,
          once(o, marks))
    check('T14 rows land in the order the window lived them',
          in_order(o, 'unique-marker-H1', 'unique-marker-H3', 'unique-marker-H4', 'Context compacted here',
                   'unique-marker-HS', 'unique-marker-H5', 'unique-marker-H6', 'unique-marker-H8',
                   'unique-marker-HT1', 'unique-marker-HT2', 'Transcript forked here', 'unique-marker-I1',
                   'unique-marker-I2'))
    check('T14 compaction numbered once across the chain', 'summary 1 of 1' in o)
    seam = [ln for ln in o.splitlines() if 'Transcript forked here' in ln]
    check('T14 the fork seam names both transcripts', len(seam) == 1 and 'hhhh-sessH' in seam[0] and 'iiii-sessI' in seam[0], seam)
    check('T14 the counter does not count copied rows twice', 'Your messages: 5 of 5 in the LOG' in e,
          e.strip().splitlines()[-1:])
    po = extract('hhhh-sessH')
    check('T14 the parent alone is unchanged (no walk down to children)',
          'unique-marker-H1' in po and 'unique-marker-HT1' in po and 'unique-marker-I1' not in po and 'forked here' not in po)
    run('sessions/t14.md', current='iiii-sessI'); a = read('sessions/t14.md')
    run('sessions/t14.md', current='iiii-sessI'); run('sessions/t14.md')
    check('T14 file records the chain', 'session_id: iiii-sessI' in a and 'continues: [hhhh-sessH]' in a, a[:120])
    check('T14 rerun identical (env set, env unset)', read('sessions/t14.md') == a)


def t15():  # a chain of three
    o, e, c = run('llll-sessL')
    marks = ['J1', 'J2', 'J3', 'J4', 'K1', 'K2', 'K3', 'K4', 'L1', 'L2']
    check('T15 three transcripts, one LOG, every row once', not once(o, marks), once(o, marks))
    check('T15 order J then K then L',
          in_order(o, 'unique-marker-J1', 'unique-marker-J4', 'unique-marker-K1', 'unique-marker-K4', 'unique-marker-L1'))
    seams = [i for i in range(len(o)) if o.startswith('Transcript forked here', i)]
    check('T15 each seam sits where its fork happened',
          len(seams) == 2 and o.find('unique-marker-J4') < seams[0] < o.find('unique-marker-K1')
          and o.find('unique-marker-K4') < seams[1] < o.find('unique-marker-L1'), seams)
    check("T15 counter counts each of the person's messages once", 'Your messages: 5 of 5 in the LOG' in e, e.strip().splitlines()[-1:])
    run('sessions/t15.md', current='llll-sessL'); a = read('sessions/t15.md')
    check('T15 chain recorded oldest first', 'continues: [jjjj-sessJ, kkkk-sessK]' in a)
    run('sessions/t15.md', current='llll-sessL')
    check('T15 rerun identical', read('sessions/t15.md') == a)
    ko = extract('kkkk-sessK')
    check('T15 the middle transcript is its own chain of two', 'unique-marker-J1' in ko and 'unique-marker-L1' not in ko
          and ko.count('Transcript forked here') == 1)


def t16():  # rewinds to one fork point: a chain, each attempt the parent of the next
    marks = ['R1', 'R2', 'R3', 'R4', 'RT', 'Rtail-reply', 'S1', 'Sone-reply', 'S2', 'Stwo-reply']
    o, e, c = run('tttt-sessS2')
    check('T16 the last attempt carries the root, the earlier attempt, and itself, every row once',
          not once(o, marks) and c == 0, once(o, marks))
    seams = [i for i in range(len(o)) if o.startswith('Transcript forked here', i)]
    f = o.find
    check('T16 order: root tail, seam, earlier attempt, seam, last attempt',
          len(seams) == 2 and f('unique-marker-R4') < f('unique-marker-RT') < f('unique-marker-Rtail-reply') < seams[0]
          < f('unique-marker-S1') < f('unique-marker-Sone-reply') < seams[1] < f('unique-marker-S2')
          < f('unique-marker-Stwo-reply'), seams)
    o1 = extract('ssss-sessS1')
    check('T16 the earlier attempt stops at itself (no walk down to the later one)',
          'unique-marker-RT' in o1 and 'unique-marker-S1' in o1 and 'unique-marker-S2' not in o1)
    o3 = extract('rrrr-sessR')
    check('T16 the root does not swallow its children', 'unique-marker-S1' not in o3 and 'unique-marker-S2' not in o3
          and 'unique-marker-Rtail-reply' in o3)
    o4, e4, c4 = run('--ancestors', 'tttt-sessS2')
    check('T16 the chain is the previous attempt, then the root (not the root alone)',
          o4.split() == ['ssss-sessS1', 'rrrr-sessR'], o4)


def t16b():  # a parent still alive when the child began is a live branch: follow none
    o, e, c = run('vvvv-sessV')
    check('T16b a live branch is extracted alone', 'unique-marker-V1' in o and 'unique-marker-W1' in o
          and 'unique-marker-W4' not in o and 'forked here' not in o)
    check('T16b says why it did not follow', 'still active' in e, e.strip().splitlines()[-3:])
    o2, e2, c2 = run('--ancestors', 'vvvv-sessV')
    check('T16b --ancestors prints nothing for it', o2.strip() == '' and c2 == 0)


def t17():  # a lone child that copied its root from the very start: direction comes from age
    o, e, c = run('uuuu-sessU')
    check('T17 child gets the root\'s tail once, then its own rows', not once(o, ['Q1', 'Q2', 'QT', 'Qtail-reply', 'U1', 'U2']), once(o, ['Q1', 'QT', 'U1']))
    check('T17 order: shared rows, root tail, seam, child rows',
          in_order(o, 'unique-marker-Q2', 'unique-marker-QT', 'unique-marker-Qtail-reply', 'Transcript forked here', 'unique-marker-U1'))
    ro = extract('qqqq-sessQ')
    check('T17 the root never follows its own child', 'unique-marker-U1' not in ro and 'forked here' not in ro)


def t18():  # --ancestors: what the wrapper asks; --forks: the census
    o, e, c = run('--ancestors', 'llll-sessL')
    check('T18 ancestors nearest first', o.split() == ['kkkk-sessK', 'jjjj-sessJ'], o)
    o, e, c = run('--ancestors', 'hhhh-sessH')
    check('T18 a root has none', o.strip() == '' and c == 0)
    o, e, c = run('--ancestors', 'iiii-sessI')
    check('T18 one parent', o.split() == ['hhhh-sessH'])
    o, e, c = run('--ancestors', 'no-such-session')
    check('T18 unknown id: no output, nonzero exit', o.strip() == '' and c != 0)
    o, e, c = run('--forks')
    check('T18 --forks lists each fork with its parent, and says how many it examined',
          'iiii-sessI  <-  hhhh-sessH' in o and 'tttt-sessS2  <-  ssss-sessS1' in o and 'ssss-sessS1  <-  rrrr-sessR' in o
          and 'vvvv-sessV  <-  (not followed)' in o and 'transcripts examined' in o and 'hhhh-sessH  <-' not in o, o)


def t19():  # a file still pinned to the parent catches up to the child
    write('sessions/t19.md', '---\nsession_id: hhhh-sessH\ndate: 2026-10-29\n---\n\n## RECAP\n\n- keep19\n\n## LOG\n\nold\n')
    o, e, c = run('iiii-sessI', 'sessions/t19.md'); a = read('sessions/t19.md')
    check('T19 YAML session_id advances to the newest transcript, chain recorded',
          'session_id: iiii-sessI' in a and 'session_id: hhhh-sessH' not in a and 'continues: [hhhh-sessH]' in a
          and 'date: 2026-10-29' in a, a[:140])
    check('T19 RECAP kept, early history now in the LOG', 'keep19' in a and 'unique-marker-H1' in a and 'unique-marker-I2' in a)
    run('sessions/t19.md')  # no id: must stay pinned to the new one
    check('T19 later refresh identical', read('sessions/t19.md') == a)
    write('sessions/t19b.md', '---\nsession_id: rrrr-sessR\n---\n\n## LOG\n\nold\n')
    run('iiii-sessI', 'sessions/t19b.md'); b = read('sessions/t19b.md')
    check('T19 an id that is NOT a descendant leaves the YAML alone',
          'session_id: rrrr-sessR' in b and 'continues:' not in b)
    # the bare form (no id): the YAML id beats the running session, so a pinned file would stay
    # on the parent forever. If the running session continues the pinned one, it moves forward.
    write('sessions/t19c.md', '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\nold\n')
    o, e, c = run('sessions/t19c.md', current='iiii-sessI'); d = read('sessions/t19c.md')
    check('T19 bare form follows the running session forward when it continues the pinned one',
          'session_id: iiii-sessI' in d and 'continues: [hhhh-sessH]' in d and 'unique-marker-I2' in d, d[:100])
    write('sessions/t19d.md', '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\nold\n')
    run('sessions/t19d.md', current='aaaa-sessA'); f = read('sessions/t19d.md')
    check('T19 bare form ignores a running session that does NOT continue the pinned one',
          'session_id: hhhh-sessH' in f and 'unique-marker-I2' not in f)


def t20():  # the ancestor's file becomes a pointer
    run('sessions/t20p.md', current='hhhh-sessH')  # a real parent file: its LOG is what the parent extracts alone
    write('sessions/t20p.md', read('sessions/t20p.md').replace('\n## LOG\n', '\n## RECAP\n\n- keep20\n\n## LOG\n', 1))
    write('sessions/t20y.md', '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\nA line the merged file does not hold, hand-written.\n')
    o, e, c = run('sessions/t14.md', current='iiii-sessI')
    check('T20 syncing the child names the ancestor file that still carries its own LOG',
          't20p.md' in e and '--stub' in e, e.strip()[-300:])
    cmd = [ln.strip() for ln in e.splitlines() if '--stub' in ln]
    check('T20 the printed --stub command quotes both paths, so it survives a space when pasted',
          cmd and '--stub "' in cmd[0] and '--into "' in cmd[0], cmd)
    o, e, c = run('--stub', 'sessions/t20p.md', '--into', 'sessions/t14.md'); p = read('sessions/t20p.md')
    check('T20 stub keeps YAML + RECAP, records where it went',
          c == 0 and 'session_id: hhhh-sessH' in p and 'continued_in: iiii-sessI' in p and 'keep20' in p, (c, e.strip()[-200:]))
    check('T20 stub drops the old LOG, points at the child file',
          'unique-marker-H1' not in p and 't14.md' in p and '## LOG' in p)
    o, e, c = run('sessions/t20p.md')
    check('T20 sync leaves a pointer file alone, and exits nonzero so a resumed stub is never silent', read('sessions/t20p.md') == p and c != 0 and 'continues' in e.lower(), e.strip()[-200:])
    write('sessions/t20x.md', '---\nsession_id: rrrr-sessR\n---\n\n## LOG\n\nstay\n')
    o, e, c = run('--stub', 'sessions/t20x.md', '--into', 'sessions/t14.md')
    check('T20 stub refuses a file that is not in the child\'s chain', c != 0 and read('sessions/t20x.md').endswith('stay\n'))
    before = read('sessions/t20y.md')
    o, e, c = run('--stub', 'sessions/t20y.md', '--into', 'sessions/t14.md')
    check('T20 stub refuses when the old LOG holds a line the new file lacks (it would be lost)',
          c != 0 and read('sessions/t20y.md') == before and 'hand-written' in o, (c, o.strip()[-200:]))
    o, e, c = run('--stub', 'sessions/t20y.md', '--into', 'sessions/t14.md', '--force')
    check('T20 --force stubs it anyway', c == 0 and 'continued_in: iiii-sessI' in read('sessions/t20y.md'))


def t21():  # a merged LOG must never be silently replaced by a partial one
    write('sessions/t21.md', '---\nsession_id: iiii-sessI\ncontinues: [hhhh-sessH]\n---\n\n## LOG\n\nKEEP-ME\n')
    hold = f'{SD}/hhhh-sessH.jsonl'
    os.rename(hold, hold + '.hold')
    try:
        o, e, c = run('sessions/t21.md')
        check('T21 missing chain parent: refuses, file untouched', c != 0 and 'KEEP-ME' in read('sessions/t21.md'), (c, e.strip()[-160:]))
        o, e, c = run('iiii-sessI')
        check('T21 a plain extract still works without the parent', c == 0 and 'unique-marker-I1' in o and 'unique-marker-H1' not in o)
        o, e, c = run('sessions/t21.md', '--allow-shorter-chain')
        check('T21 the override writes the shorter LOG and drops the stale chain',
              c == 0 and 'KEEP-ME' not in read('sessions/t21.md') and 'continues:' not in read('sessions/t21.md'))
        check('T21 the override keeps a copy of the merged LOG it replaced',
              os.path.exists(f'{PROJ}/sessions/t21.md.replaced') and 'KEEP-ME' in read('sessions/t21.md.replaced'))
    finally:
        os.rename(hold + '.hold', hold)
    # the same file, asked to take an UNRELATED session: also a replacement of a merged LOG
    write('sessions/t21b.md', '---\nsession_id: iiii-sessI\ncontinues: [hhhh-sessH]\n---\n\n## LOG\n\nKEEP-ME-TOO\n')
    o, e, c = run('rrrr-sessR', 'sessions/t21b.md')
    check('T21 a merged window refuses an unrelated session\'s LOG', c != 0 and 'KEEP-ME-TOO' in read('sessions/t21b.md'),
          (c, o.strip()[-120:]))
    run('rrrr-sessR', 'sessions/t21b.md', '--allow-shorter-chain'); b2 = read('sessions/t21b.md')
    check('T21 the override on a foreign id keeps the replaced LOG and drops the stale chain',
          'continues:' not in b2 and 'KEEP-ME-TOO' in read('sessions/t21b.md.replaced'))


def t24():  # a parent resumed AFTER the merged file was synced; and a fork too quick to tell from a copy
    run('sessions/t24p.md', current='hhhh-sessH')   # the parent's own file, made while it was quiet
    run('sessions/t14.md', current='iiii-sessI'); before = read('sessions/t14.md')
    with open(f'{SD}/hhhh-sessH.jsonl', 'a', encoding='utf-8', newline='') as f:
        f.write(json.dumps(U('hhhh-sessH', 'hx', 'ht2', D3 + '10:00:00.000Z', 'resumed later, unique-marker-HX', True)) + '\n')
    try:
        o, e, c = run('sessions/t14.md', current='iiii-sessI')
        check('T24 a parent that gets rows after the fork turns the chain into a live branch: refuse, file untouched',
              c != 0 and read('sessions/t14.md') == before and 'still active' in e, (c, e.strip()[-200:]))
        o, e, c = run('--stub', 'sessions/t24p.md', '--into', 'sessions/t14.md')
        check('T24 --stub reads the old TRANSCRIPT too, so rows no file holds yet block it',
              c != 0 and 'its transcript' in o and 'continued_in' not in read('sessions/t24p.md'), (c, o.strip()[-200:]))
    finally:
        write_jsonl('hhhh-sessH', HP)
        os.utime(f'{SD}/hhhh-sessH.jsonl', (now - 900, now - 900))
    o, e, c = run('--ancestors', 'xxxx-sessX')
    check('T24 a fork whose first copied row is under 2 s older than the new transcript goes unfollowed (known limit)',
          o.strip() == '' and c == 0)


def t26():  # sub-agents' reports
    o, e, c = run('nnnn-sessN')
    check("T26 a report on a user row is in the LOG, labelled with what the agent was launched to do",
          '### ⌁ Agent report: Cold read N' in o and 'report-body-N1' in o)
    check('T26 the report sits in a fence longer than its own fences, every line indented',
          '````text\n    # Report N' in o and '    code-in-report-N\n    ```\n' in o and '    keep-gap-bottom\n````' in o)
    check("T26 no line of a report sits at column zero",
          not re.search(r'^(session_id:|## LOG|> forged-turn-N|---$)', o, re.M), re.findall(r'^(?:session_id:|## LOG|> forged|---$).*', o, re.M))
    check("T26 blank lines inside a report are kept as sent", '    keep-gap-top\n\n\n\n    keep-gap-bottom' in o)
    check('T26 the label is the launch description on one line', '### ⌁ Agent report: Cold read N\n' in o)
    check('T26 a report on a row with no handbackReportText is read from the body, de-indented',
          '    report-body-N3\n\n      indented-N3' in o)
    check("T26 and the app's preamble ahead of it stays out", 'Subagent hand-back' not in o and 'The report follows' not in o)
    check('T26 a report holding a fence of five sits in a fence of six',
          '``````text\n    `````\n    five-ticks-N7\n    `````\n``````' in o)
    check('T26 the same words handed back twice are written twice', o.count('report-body-N4') == 2)
    check("T26 a hand-back row without the isMeta flag is still a report, not the person's turn",
          'report-body-N5' in o and 'wrapper-text-N5' not in o)
    check('T26 a report the app cut to a preview says so', 'too large for the app to deliver whole' in o and 'preview-N6' in o)
    check('T26 the sync says how many reports it wrote, and counts as launched only a call whose result names an agent',
          'Agent reports: 8 in the LOG as report blocks (1 agent launched)' in e, e.strip().splitlines()[-3:])
    tail = e.strip().splitlines()[-2:]
    check("T26 the report count sits on the line before the person's count, which stays last",
          len(tail) == 2 and tail[0].startswith('Agent reports:') and tail[1].startswith('Your messages:'), tail)
    check("T26 a report that rode the queue is in too, labelled by agent type when the launch wasn't seen",
          '### ⌁ Agent report: web-fetch' in o and 'report-body-N2' in o)
    check('T26 a report that arrives on two rows is written once', o.count('report-body-N2') == 1)
    check('T26 a block has one blank line before it and one after, and its note line names the agent',
          '\n\n### ⌁ Agent report: web-fetch\n\n*What a sub-agent (web-fetch, `agentN2b`) sent back, as it arrived. '
          'Neither of us said it.*\n\n````text\n    report-body-N2\n````\n\n### ⌁ Agent report:' in o)
    check("T26 the app's wrapper around a report stays out", 'wrapper-text-N' not in o and 'wrapper-N2' not in o)
    check("T26 another session's message is still left out", 'peer-session-message-N' not in o)
    check('T26 reports land where they arrived',
          0 <= o.find('unique-marker-N0') < o.find('Report N') < o.find('report-body-N2') < o.find('reply-N1'))
    check("T26 the person's count ignores reports", 'Your messages: 1 of 1 in the LOG' in e, e.strip().splitlines()[-1:])
    run('sessions/t26.md', current='nnnn-sessN'); a = read('sessions/t26.md')
    run('sessions/t26.md', current='nnnn-sessN'); b = read('sessions/t26.md')
    check('T26 a second sync of the same file changes nothing', a == b and a.count('report-body-N1') == 1)
    o2, e2, c2 = run('oooo-sessO')
    check('T26 agents launched and no report handed back: the sync says so',
          'Agent reports: 0 in the LOG as report blocks (1 agent launched)' in e2 and 'None arrived as a hand-back' in e2,
          e2.strip().splitlines()[-3:])
    o3, e3, c3 = run('aaaa-sessA')
    check('T26 a session with no agents prints no report count, and has no report heading',
          'Agent reports' not in e3 and '⌁' not in o3)
    o4, e4, c4 = run('pppp-sessP')
    check("T26 shapes the app hasn't sent yet don't stop a sync (a tool input that isn't an object, ids and names that aren't text)",
          c4 == 0 and 'report-body-P1' in o4 and '### ⌁ Agent report: 678' in o4, (c4, e4.strip()[-200:]))
    check("T26 an agent type with odd spacing sits on one line, in the heading and in the note",
          '### ⌁ Agent report: two word type\n' in o4 and '(two word type, `agentP2a`)' in o4)
    check('T26 a message holding control characters comes through as written, beside a report',
          '> ' + ODD in o4 and o4.count('report-body-P1') == 1)


def stage_repo():  # a throwaway system root with the real wrapper and extractor in their shipped places
    os.makedirs(f'{PROJ}/Core/skills/sync', exist_ok=True)
    os.makedirs(f'{PROJ}/Core/sessions', exist_ok=True)
    shutil.copy(SCRIPT_SRC, f'{PROJ}/Core/skills/sync/extract-session.py')
    shutil.copy(SYNC_SH, f'{PROJ}/Core/skills/sync/sync-session.sh')
    return f'{PROJ}/Core/sessions'


def wrapper_tests_run(name):
    if not os.path.exists(SYNC_SH):
        skipped.append(f'{name}: no sync-session.sh beside {SCRIPT_SRC}')
    elif not BASH:
        skipped.append(f'{name}: bash not found')
    else:
        return True
    return False


def t22():  # the wrapper finds the window's file by the parent's id
    if not wrapper_tests_run('T22'):
        return
    d = stage_repo()
    target = f'{d}/2026-10-29-hhhh.md'
    put(target, '---\nsession_id: hhhh-sessH\n---\n\n## RECAP\n\n- keep22\n\n## LOG\n\nold\n')
    r = wrapper('iiii-sessI')
    a = read_abs(target)
    check('T22 wrapper resolves the running session\'s file through its parent',
          r.returncode == 0 and 'Target: Core/sessions' in r.stdout and '2026-10-29-hhhh.md' in r.stdout, (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    check('T22 and brings that file up to the newest transcript',
          'session_id: iiii-sessI' in a and 'continues: [hhhh-sessH]' in a and 'unique-marker-H1' in a
          and 'unique-marker-I2' in a and 'keep22' in a)
    os.remove(target)


def t27():  # the wrapper matches a session file by its frontmatter, never by its body
    if not wrapper_tests_run('T27'):
        return
    d = stage_repo()
    # A sorts first and only QUOTES N's header in its LOG (as a report or the AI's own text can).
    a_path, n_path = f'{d}/2026-10-28-aaaa27.md', f'{d}/2026-10-29-nnnn27.md'
    a_text = '---\nsession_id: gggg-sessG\n---\n\n## LOG\n\nkeep-A27\n\nsession_id: nnnn-sessN\n'
    put(a_path, a_text)
    put(n_path, '---\nsession_id: nnnn-sessN\n---\n\n## LOG\n\nstale-N27\n')
    r = wrapper('nnnn-sessN')
    check("T27 a session's sync targets the file whose FRONTMATTER names it",
          r.returncode == 0 and '2026-10-29-nnnn27.md' in r.stdout, (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    check('T27 and refreshes it', 'unique-marker-N0' in read_abs(n_path) and 'stale-N27' not in read_abs(n_path))
    check("T27 a file that only quotes that id in its body is left alone", read_abs(a_path) == a_text)
    check("T27 and is not counted as a second file for the session", 'More than one session file' not in r.stdout + r.stderr,
          (r.stdout[-300:], r.stderr[-300:]))
    os.remove(a_path); os.remove(n_path)
    # The fork path: a file pinned to the parent is still the window's file when `continued_in:`
    # appears only in its body.
    h_path = f'{d}/2026-10-29-hhhh27.md'
    put(h_path, '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\ncontinued_in: quoted-only\n')
    r = wrapper('iiii-sessI')
    check("T27 a quoted `continued_in:` in the body doesn't make a file a pointer",
          r.returncode == 0 and '2026-10-29-hhhh27.md' in r.stdout and 'session_id: iiii-sessI' in read_abs(h_path),
          (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.remove(h_path)
    # A file written on Windows has CRLF line endings. Its frontmatter must still be read.
    w_path = f'{d}/2026-10-29-nnnn27w.md'
    put(w_path, '---\r\ndate: 2026-10-29\r\nsession_id: nnnn-sessN\r\n---\r\n\r\n## LOG\r\n\r\nstale-W27\r\n')
    r = wrapper('nnnn-sessN')
    check('T27 a session file with Windows line endings is matched by its frontmatter',
          r.returncode == 0 and '2026-10-29-nnnn27w.md' in r.stdout and 'no session_id match' not in r.stdout
          and 'unique-marker-N0' in read_abs(w_path), (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.remove(w_path)
    # The opening line the extractor also accepts: `---` with a trailing space.
    s_path = f'{d}/2026-10-29-nnnn27s.md'
    put(s_path, '--- \nsession_id: nnnn-sessN\n---\n\n## LOG\n\nstale-S27\n')
    r = wrapper('nnnn-sessN')
    check('T27 a frontmatter line with a trailing space is still a frontmatter line',
          r.returncode == 0 and '2026-10-29-nnnn27s.md' in r.stdout and 'unique-marker-N0' in read_abs(s_path),
          (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.remove(s_path)
    # Things that aren't readable files and sort before the target must not hide it: a folder
    # with a session file's name, then a link to nowhere.
    n_path, folder, broken = f'{d}/2026-10-29-nnnn27.md', f'{d}/2026-01-01-folder27.md', f'{d}/2026-01-01-broken27.md'
    put(n_path, '---\nsession_id: nnnn-sessN\n---\n\n## LOG\n\nstale-N27\n')
    os.makedirs(folder)
    r = wrapper('nnnn-sessN')
    check("T27 a folder named like a session file doesn't hide the files listed after it",
          r.returncode == 0 and '2026-10-29-nnnn27.md' in r.stdout and 'unique-marker-N0' in read_abs(n_path),
          (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.rmdir(folder)
    put(n_path, '---\nsession_id: nnnn-sessN\n---\n\n## LOG\n\nstale-N27\n')
    try:
        os.symlink(os.path.join(S, 'nowhere', 'gone.md'), broken)
    except (OSError, NotImplementedError):   # no permission to make links (some Windows setups)
        skipped.append("T27 unopenable-file case: couldn't make a broken link here")
    else:
        r = wrapper('nnnn-sessN')
        check("T27 a file that can't be opened doesn't hide the files listed after it",
              r.returncode == 0 and '2026-10-29-nnnn27.md' in r.stdout and 'unique-marker-N0' in read_abs(n_path),
              (r.returncode, r.stdout[-200:], r.stderr[-200:]))
        os.remove(broken)
    os.remove(n_path)


def t27b():  # two files recording one session_id: stop and name them, don't pick one
    if not wrapper_tests_run('T27b'):
        return
    d = stage_repo()
    # The copy a file-syncing service makes ("name 2.md") sorts AHEAD of the real file.
    copy_path, real_path = f'{d}/2026-10-29-nnnn28 2.md', f'{d}/2026-10-29-nnnn28.md'
    copy_text = '---\nsession_id: nnnn-sessN\n---\n\n## LOG\n\nstale-copy-28\n'
    real_text = '---\nsession_id: nnnn-sessN\n---\n\n## RECAP\n\n- keep-real-28\n\n## LOG\n\nstale-real-28\n'
    put(copy_path, copy_text); put(real_path, real_text)
    r = wrapper('nnnn-sessN')
    check('T27b two files recording one session_id stop the sync, and both are named',
          r.returncode == 1 and 'More than one session file records this session_id' in r.stdout
          and '2026-10-29-nnnn28 2.md' in r.stdout and '2026-10-29-nnnn28.md\n' in r.stdout, (r.returncode, r.stdout[-300:], r.stderr[-200:]))
    check('T27b neither file is written', read_abs(copy_path) == copy_text and read_abs(real_path) == real_text)
    check('T27b the way out it prints is the wrapper with a path', 'Core/skills/sync/sync-session.sh "<path>"' in r.stdout, r.stdout[-300:])
    r = wrapper('nnnn-sessN', 'Core/sessions/2026-10-29-nnnn28.md')
    check('T27b passing a path syncs that file and leaves the other alone',
          r.returncode == 0 and 'unique-marker-N0' in read_abs(real_path) and 'keep-real-28' in read_abs(real_path)
          and read_abs(copy_path) == copy_text and 'More than one session file' not in r.stdout + r.stderr,
          (r.returncode, r.stdout[-300:], r.stderr[-200:]))
    os.remove(copy_path)
    put(real_path, real_text)
    r = wrapper('nnnn-sessN')
    check('T27b with the copy gone, a plain sync works again',
          r.returncode == 0 and '2026-10-29-nnnn28.md' in r.stdout and 'unique-marker-N0' in read_abs(real_path),
          (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.remove(real_path)
    # The fork path. The window's file is pinned to the parent and has a space in its name:
    # it must be found whole, not cut in two at the space.
    spaced = f'{d}/2026-10-29-hhhh28 2.md'
    put(spaced, '---\nsession_id: hhhh-sessH\n---\n\n## RECAP\n\n- keep-spaced-28\n\n## LOG\n\nold\n')
    r = wrapper('iiii-sessI')
    made = sorted(os.listdir(d))
    check('T27b a file pinned to the parent whose name holds a space is found whole',
          r.returncode == 0 and 'Target: Core/sessions/2026-10-29-hhhh28 2.md' in r.stdout
          and 'session_id: iiii-sessI' in read_abs(spaced) and 'keep-spaced-28' in read_abs(spaced)
          and made == ['2026-10-29-hhhh28 2.md'], (r.returncode, r.stdout[-200:], r.stderr[-200:], made))
    # Two files pinned to the parent, neither a pointer: stop there too.
    put(spaced, '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\nold-copy\n')
    twin = f'{d}/2026-10-29-hhhh28.md'
    put(twin, '---\nsession_id: hhhh-sessH\n---\n\n## LOG\n\nold-real\n')
    r = wrapper('iiii-sessI')
    check('T27b two files pinned to the transcript this one continues stop the sync too',
          r.returncode == 1 and 'More than one session file records the transcript this one continues' in r.stdout
          and 'old-copy' in read_abs(spaced) and 'old-real' in read_abs(twin), (r.returncode, r.stdout[-300:], r.stderr[-200:]))
    check("T27b there the way out names this session's id, since the files are pinned to the earlier one",
          'Core/skills/sync/extract-session.py iiii-sessI "<path>"' in r.stdout, r.stdout[-300:])
    # Follow it, with no session variable set (the case where the wrapper with a path would stop
    # at the earlier transcript's end): the file moves forward, and a plain sync works again.
    o, e, c = run('iiii-sessI', 'Core/sessions/2026-10-29-hhhh28.md')
    r = wrapper('iiii-sessI')
    check('T27b following it brings that file up to this session, and a plain sync then finds it',
          c == 0 and 'session_id: iiii-sessI' in read_abs(twin) and 'unique-marker-I2' in read_abs(twin)
          and r.returncode == 0 and 'Target: Core/sessions/2026-10-29-hhhh28.md' in r.stdout and 'old-copy' in read_abs(spaced),
          (c, e.strip()[-200:], r.returncode, r.stdout[-200:]))
    # ...but a pointer (a file already stubbed) beside the live one is not a second file.
    put(twin, '---\nsession_id: hhhh-sessH\ncontinued_in: zzzz\n---\n\n## LOG\n\n*pointer*\n')
    r = wrapper('iiii-sessI')
    check('T27b a pointer beside the live file is not counted',
          r.returncode == 0 and 'Target: Core/sessions/2026-10-29-hhhh28 2.md' in r.stdout
          and 'session_id: iiii-sessI' in read_abs(spaced), (r.returncode, r.stdout[-200:], r.stderr[-200:]))
    os.remove(spaced); os.remove(twin)


def t20b():  # a file in another encoding beside the output (a note saved by some other program)
    os.makedirs(f'{PROJ}/sessions20b', exist_ok=True)
    with open(f'{PROJ}/sessions20b/notes.md', 'wb') as f:
        f.write(b'caf\xe9 \xff\xfe not UTF-8\n')
    o, e, c = run('sessions20b/t20b.md', current='iiii-sessI')
    done = os.path.exists(f'{PROJ}/sessions20b/t20b.md') and 'unique-marker-I2' in read('sessions20b/t20b.md')
    check('T20b a file in another encoding beside the output does not stop a sync', c == 0 and done, (c, e.strip()[-200:]))


for name, fn in [('T1', t1), ('T2', t2), ('T3', t3), ('T4', t4), ('T5', t5),
                 ('T6', t6), ('T7', t7), ('T8', t8), ('T9', t9), ('T10', t10), ('T11', t11), ('T12', t12),
                 ('T13', t13), ('T14', t14), ('T15', t15), ('T16', t16), ('T16b', t16b), ('T17', t17), ('T18', t18),
                 ('T19', t19), ('T20', t20), ('T20b', t20b), ('T21', t21), ('T22', t22), ('T24', t24), ('T26', t26),
                 ('T27', t27), ('T27b', t27b)]:
    safe(name, fn)
    # T1 is the only test of folder creation; make sure later tests get to
    # check their own file shape even when T1 failed on it
    os.makedirs(f'{PROJ}/sessions', exist_ok=True)

for n, ok, d in results:
    print(('PASS ' if ok else 'FAIL ') + n + (f'   [{d}]' if d and not ok else ''))
for s in skipped:
    print('SKIP ' + s)
passed = sum(ok for _, ok, _ in results)
print(f"{passed}/{len(results)} passed" + (f", {len(skipped)} skipped" if skipped else '')
      + f"   (script: {SCRIPT_SRC}, Python {sys.version.split()[0]})")
shutil.rmtree(S, ignore_errors=True)
sys.exit(0 if passed == len(results) else 1)
