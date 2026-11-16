# Session log for Linear MS-61

How to draft the MS-61 comment that records a working session. Use it when Marcos asks for the MS-61 comment, normally at the end of a session.

**Draft only.** Never post to Linear. Never commit, push or change anything for this task. The output is text for Marcos to review.

## 1. What Marcos states, and when

At the end of each GitHub issue, Marcos states:

- **net hours** for the issue, in quarter-hour steps (0.75 h)
- **span**: start and end of the stretch of time the hours fall within (HH:MM–HH:MM), and whether it had breaks

Record both in `docs/timelog.md` when stated. Hours are time logged per issue, not the length of a sitting. Never compute an end time from a start and a duration.

If a value is missing when the comment is drafted, ask for it before drafting. Do not write a placeholder.

## 2. What the agent collects, and from where

| Fact | Source |
| -- | -- |
| GitHub issues worked; time each was closed | `gh` |
| PRs: number, time opened, time merged | `gh` |
| Last code commit: short hash and commit time; the merge commit that brought it to main and its time | `git` |
| Docs-only session: last commit with its message, and the last code commit (unchanged, with its date) | `git` |
| New or amended Ds | `docs/decisions.md` |
| Tests: total passing locally; CI passed and skipped | local run or the record it came from (say which); CI log |
| Deliberate breaks made, and how many were caught | session record |
| Review: blocking findings, the fix commit, what was left as is | PR review |
| Real runs (imports, eval, proposals) and their counts | run output or `results.json` |
| Marcos's rulings | the session; only decisions Marcos made |
| Slip and total logged against the time box | `docs/timelog.md`, D18, D33, D36 |

Take every time, hash and number from these sources. Never estimate one.

## 3. Who did what

In the comment, "I", "me" and "my" mean Marcos. Actions by the agent are written as "the agent …".

Give an actor for every action a human could have done: typed or copied data, ran a real call or import, confirmed a mapping, fixed a file, made a ruling. If the session does not show who did it, ask before drafting.

## 4. Format

```
DD.MM.YYYY — GitHub issue(s) #…, <short title>, X h <in one sitting | over N sittings>; weeks 3–4 slip X h <under|over> plan (X h logged since 02.11.2026 against Y h planned for #…). Z h logged against the time box in total.

- GitHub issue #N, <what> (X h): <one paragraph: what was built or changed; rulings as "My rulings: …"; Ds; verification with numbers; review outcome>. PR #N, merged; GitHub issue #N closed HH:MM CET.
- PR(s) #N, `CLAUDE.md` handover(s) pointing to #…, merged.

<timing note>
Last code commit `<hash>`, committed HH:MM CET; reached main through merge commit `<hash>` at HH:MM CET.
No prospect or client names in file contents across all commits, commit messages, or GitHub issues and PRs (checked DD.MM.YYYY).
```

- Hours per issue in the bullet only when more than one issue was worked.
- **Slip** is counted as D33 and D18 define it, while a time box is running. Give the arithmetic outside the comment. If a review trigger is reached (2 h slip, or the next review's logged hours), say so in the header.
- **In the extension (D36)** there is no slip and no review trigger. The header's slip clause and its last sentence become one: "Z h logged against the 40 h cap, Y h left; no slip or review trigger in the extension (D36)." When the total reaches the 40 h cap, the header says so. The calendar end is held outside the repository and is not flagged here.
- **Timing note:** state each issue's span with its net hours ("#N's X h fall within HH:MM–HH:MM, with breaks"). Then name any commit, merge or PR that falls outside every stated span, with both times. Say "not timed" only if Marcos said the work was not timed.
- **Docs-only session:** replace the commit line with "No code commit in this session (docs only). Last commit `<hash>` "<message>", committed HH:MM:SS CET. Last code commit unchanged: `<hash>` (<date>)."

## 5. Name check

Run from the repo root:

```
bash /c/Users/Work/Documents/solo-projects/.config/name-check/check.sh
```

Never open, print or copy the name list, and never refer to its contents anywhere in the repo or on GitHub.

- **PASS:** add the closing line with today's date.
- **FAIL:** report the count per source and stop. No closing line.
- **Script or list not found:** say so. No closing line.

## 6. Style

- English, past tense, plain. German verbatim for named terms (e.g. auf Anfrage).
- Backticks for files, commands, flags and hashes.
- Dates DD.MM.YYYY, times HH:MM CET.
- Suppliers by their labels: A, B, Kaiser, WAGO, V0926. No prospect or client names.
- About as long as earlier comments of a similar session. Leave out what the repository already holds in detail: minor file paths, nits left as is, internal identifiers.

## 7. Output

In this order, and nothing else:

1. The comment, in one code block, ready to paste.
2. The slip arithmetic; in the extension, the hours logged and left against the 40 h cap (D36).
3. **Could not verify:** each item with the fact that is missing and where it would come from. Empty if everything was verified.
