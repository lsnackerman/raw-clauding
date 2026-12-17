#!/bin/bash
#
# sync-session.sh — refresh the LOG in the current session's file.
#
# Auto-detects target in two stages — SOURCE pick, then DESTINATION match:
#   1. SOURCE: which session am I? — `$CLAUDE_CODE_SESSION_ID` when the harness
#      provides it (deterministic, concurrency-safe); else the most-recently-modified
#      JSONL in this project's dir (recency — correct only when running solo).
#   2. JSONL filename IS the session_id (by Claude Code convention)
#   3. DESTINATION: find the session file in Core/sessions/ whose YAML session_id matches.
#
# Both stages matter and they fail differently. A wrong DESTINATION match would
# cross-contaminate (splice session A's log into session B's file) — stage 3 prevents
# that. A wrong SOURCE pick is benign but SILENT: it syncs the *other* session
# correctly into its own file and reports success, while yours stays stale. Stage 1's
# env-var preference is what closes that. When in doubt under concurrency, pass the
# path explicitly.
#
# Falls back to "TODAY's most-recent dated session file" if no session_id match (e.g.,
# a session file created before this script was hardened, or an environment where the
# Claude Code JSONLs aren't reachable). The fallback is scoped to today's date so a
# failed match can never silently splice this session into an OLD file — with no
# today-dated file it fails loud rather than guessing. Pass an explicit path to be sure.
#
# Usage:
#   bash Core/skills/sync/sync-session.sh                   # auto-detect via session_id match
#   bash Core/skills/sync/sync-session.sh path/to/x.md      # specific session file
#
# Colocated with /sync skill — script lives in the skill folder that owns it.
# Supporting doctrine in sync/SKILL.md (philosophy + architecture) and sync/edge-cases.md.
#
# Hardened: auto-detect by session_id match, not recency. The earlier "ls -t" version
# could silently extract the wrong JSONL when yesterday's session file was the most
# recent on disk — its cached YAML session_id became the source of truth, and the
# Python script faithfully extracted yesterday's transcript. The fix flips the direction:
# start from the live JSONL (which IS the current session by Claude Code convention),
# find the session file that matches it. Primary-key over heuristic.

set -euo pipefail

# Navigate to system root (three levels up from Core/skills/sync/)
cd "$(dirname "$(readlink -f "$0" 2>/dev/null || greadlink -f "$0" 2>/dev/null || echo "$0")")/../../.." || exit 1

EXTRACT="Core/skills/sync/extract-session.py"
SESSIONS_DIR="Core/sessions"

# A working Python, not just one on PATH: on Windows `python3` is often the Microsoft
# Store stub, which exists and fails when run. Override with $PYTHON.
# (Found up here because the fork lookup below needs it as well as the extract at the end.)
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  for cand in python3 python py; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then
      PYTHON="$cand"; break
    fi
  done
fi
if [ -z "$PYTHON" ]; then
  echo "✗ No working Python found (tried python3, python, py). Set \$PYTHON to the interpreter path." >&2
  exit 1
fi

LEAF=""
if [ $# -gt 0 ]; then
  TARGET="$1"
else
  if [ ! -d "$SESSIONS_DIR" ]; then
    echo "No sessions folder: $SESSIONS_DIR"
    exit 1
  fi

  # Architecturally-correct auto-detect: find current session's JSONL, match by session_id.
  # Project slug = pwd with EVERY non-alphanumeric character → -
  # Converting only "/" (the obvious guess) is wrong for any folder with a space,
  # underscore, dot, or plus — and that failure is silent: the computed slug simply
  # doesn't exist, so capture finds nothing and the session log comes out empty.
  # Same rule as Core/scripts/ensure-symlinks.sh.
  # On native Windows (Git Bash), Claude Code names the folder from the Windows path
  # (C:\Users\x\sys -> C--Users-x-sys), not Git Bash's /c/Users/x/sys; `pwd -W` gives it.
  case "$(uname -s 2>/dev/null)" in
    MINGW*|MSYS*|CYGWIN*) PROJECT_SLUG=$(pwd -W | sed 's|[^a-zA-Z0-9]|-|g') ;;
    *)                    PROJECT_SLUG=$(pwd | sed 's|[^a-zA-Z0-9]|-|g') ;;
  esac
  PROJECTS_DIR="$HOME/.claude/projects/$PROJECT_SLUG"
  TARGET=""

  if [ -d "$PROJECTS_DIR" ]; then
    SESSION_ID=""

    # SOURCE PICK — prefer the session id the harness hands us. This is the only
    # deterministic option when more than one session is open: recency picks whichever
    # session wrote LAST, which under concurrency is routinely not yours. That failure
    # is benign but SILENT — the destination match below then pairs the other session's
    # JSONL with its own .md and syncs it correctly, so you get a success message while
    # YOUR log stays stale.
    if [ -n "${CLAUDE_CODE_SESSION_ID:-}" ] && [ -f "$PROJECTS_DIR/$CLAUDE_CODE_SESSION_ID.jsonl" ]; then
      SESSION_ID="$CLAUDE_CODE_SESSION_ID"
    else
      # Fallback source pick: most-recent JSONL. Still correct for single-session runs
      # and for environments that don't set the variable (e.g. Cursor).
      #
      # NOTE: the trailing `|| true` on these substitutions is load-bearing under
      # `set -euo pipefail`: a `grep|head` (or `ls|head`) that finds no match exits
      # non-zero, and WITHOUT `|| true` the failing command-substitution kills the
      # whole script at the assignment — BEFORE the fallback + fail-loud message below
      # can run. Symptom: sync exits silently (exit 1, empty output) when no session
      # file exists yet (e.g. a session that never ran /pickup, so no shell was stubbed).
      LATEST_JSONL=$(ls -t "$PROJECTS_DIR"/*.jsonl 2>/dev/null | head -1 || true)
      if [ -n "$LATEST_JSONL" ]; then
        SESSION_ID=$(basename "$LATEST_JSONL" .jsonl)
      fi
    fi

    # Files whose FRONTMATTER (the block between the first two `---` lines) has a line starting
    # with $1. Never the body: a LOG quotes other sessions' headers, in the AI's own text and
    # inside sub-agents' reports. A whole-file search takes such a quote for the header, so a
    # session whose id is quoted in ANOTHER session's file refreshes that file, exits 0, and
    # leaves its own stale.
    # Only regular files are handed over, and awk opens each one by hand, so a folder with a
    # session file's name, a broken link, or a file it has no permission to read is skipped
    # and the files after it are still read. Some awks stop at the first one they can't open.
    # Trailing spaces and \r come off each line first: Python on Windows writes a session file
    # with CRLF line endings, and the extractor reads `--- ` as a frontmatter line too.
    fm_files() {
      local want="$1" f; shift
      local files=()
      for f in "$@"; do
        if [ -f "$f" ]; then files+=("$f"); fi
      done
      if [ ${#files[@]} -eq 0 ]; then return 0; fi
      awk -v want="$want" 'BEGIN {
        for (i = 1; i < ARGC; i++) {
          f = ARGV[i]; n = 0
          while ((getline line < f) > 0) {
            sub(/[ \t\r]+$/, "", line); n++
            if (n == 1) { if (line != "---") break; continue }
            if (line == "---") break
            if (index(line, want) == 1) { print f; break }
          }
          close(f)
        }
      }' "${files[@]}" 2>/dev/null || true
    }

    # One window should have one file. When more than one file records the same id, stop and
    # name them; don't pick. The first one listed is often the wrong one: a sync conflict copy
    # ("name 2.md") sorts ahead of the real file, and refreshing it leaves the real file stale
    # behind a success message. A second file made by a later wrap of the same session is the
    # other way to get here.
    one_or_stop() {   # $1 = what was looked for, $2 = the matching files, one per line, $3 = the way out
      if [ "$(printf '%s\n' "$2" | grep -c . || true)" -gt 1 ]; then
        echo "✗ More than one session file records $1:"
        printf '%s\n' "$2" | sed 's/^/    /'
        echo "  Nothing was synced. Sync the one you mean (edge-cases.md § Forked transcripts):"
        echo "    $3"
        exit 1
      fi
    }

    if [ -n "$SESSION_ID" ]; then
      # Match session file by YAML session_id (handles concurrent sessions correctly)
      # Frontmatter only: a different session whose conversation only QUOTES this id
      # must not match, or its file gets refreshed in place of yours.
      TARGET=$(fm_files "session_id: $SESSION_ID" "$SESSIONS_DIR"/20*.md)
      one_or_stop "this session_id ($SESSION_ID)" "$TARGET" "bash Core/skills/sync/sync-session.sh \"<path>\""

      # The desktop app can fork a window into a NEW transcript (new session id) while the
      # window's file is still pinned to an earlier id. No file carries this id, so ask the
      # extractor which transcripts this one continues (nearest first) and use the file pinned
      # to the first of them that is not a pointer. The extractor then moves the file's
      # session_id forward and folds the whole chain into one LOG (edge-cases.md § Forked
      # transcripts). Without this, one window ends up with two session files.
      # (`tr -d '\r'`: Python on Windows ends its lines with CRLF, and a stray \r on an id
      # would make the match below miss.)
      if [ -z "$TARGET" ]; then
        for ANC in $("$PYTHON" "$EXTRACT" --ancestors "$SESSION_ID" 2>/dev/null | tr -d '\r' || true); do
          LIVE=""   # the files pinned to this earlier transcript that are not pointers
          while IFS= read -r F; do   # read by line: a file name can hold a space
            [ -n "$F" ] || continue
            if [ -z "$(fm_files 'continued_in:' "$F")" ]; then LIVE="${LIVE:+$LIVE
}$F"; fi
          done <<< "$(fm_files "session_id: $ANC" "$SESSIONS_DIR"/20*.md)"
          # The way out names this session's id: the files are pinned to the EARLIER transcript,
          # and without the id a sync of one of them would stop at that transcript's end.
          one_or_stop "the transcript this one continues ($ANC)" "$LIVE" \
            "$PYTHON $EXTRACT $SESSION_ID \"<path>\""
          if [ -n "$LIVE" ]; then TARGET="$LIVE"; LEAF="$SESSION_ID"; break; fi
        done
      fi
    fi
  fi

  # Fallback: TODAY's most-recent session file. Scoped to today so a failed session_id
  # match can never silently splice this session into an OLD file.
  if [ -z "$TARGET" ]; then
    TODAY=$(date +%Y-%m-%d)
    TARGET=$(ls -t "$SESSIONS_DIR/$TODAY"-*.md 2>/dev/null | grep -Ev 'README|INDEX|THREADS' | head -1 || true)
    if [ -n "$TARGET" ]; then
      echo "⚠ Auto-detect: no session_id match — fell back to today's most-recent .md ($TARGET). Pass an explicit path if this is wrong."
    fi
  fi

  # No today-file (e.g. a spanning/multi-day session dated an earlier day): don't silently
  # grab an old file — fail loud, but NAME the most-recent candidate so it's a one-copy fix.
  if [ -z "$TARGET" ]; then
    SUGGEST=$(ls -t "$SESSIONS_DIR"/20*.md 2>/dev/null | grep -Ev 'README|INDEX|THREADS' | head -1 || true)
    echo "✗ No session file to sync. sync-session.sh only *refreshes* an existing session file — it never creates one, and no today-dated file exists in $SESSIONS_DIR."
    [ -n "$SUGGEST" ] && echo "  Most-recent candidate (a spanning session likely lives here): $SUGGEST"
    echo "  Fix: create the session shell first (/wrap creates one — /pickup does NOT), or pass the path explicitly →  $0 Core/sessions/{date}-{hash}.md"
    exit 1
  fi
fi

echo "Target: $TARGET"
if [ -n "$LEAF" ]; then
  "$PYTHON" "$EXTRACT" "$LEAF" "$TARGET"
else
  "$PYTHON" "$EXTRACT" "$TARGET"
fi
