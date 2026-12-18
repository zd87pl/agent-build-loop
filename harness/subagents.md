# Subagents

Use a subagent only when `program.md` allows the extra attempt budget and the subtask has a boundary you can check.

- Give each subagent one role, the relevant files, and a fresh context. Do not hand it the whole history.
- The parent owns the attempt record, the verdict, and the pull request. A subagent does not merge, push, or deploy.
- Do not spawn subagents in a loop to spend the budget. The complexity line in `program.md` is a cap.
- If a subagent's result disagrees with `./checks.sh`, the checks win.
- A harness-improvement probe is not a swarm. Probe the base and the candidate on the same task, then blind-select.

Cloud coding agents, Codex, Claude Code, and a local editor session are all implementers. They follow this file and `AGENTS.md`. Which process runs the edit does not change the contract.
