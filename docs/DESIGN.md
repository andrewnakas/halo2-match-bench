# How it works

## The tasks
`tasks/tasks.json` names 103 functions: every game function that was still open on 2026-12-21 (82), and every function of the physics library that
was open at the end of 2026-11-17 (21). `scripts/make_tasks.py` writes it from the decompilation's git history. It holds addresses, sizes and
file names, no source.

`history_score` is how far the game function's version on main was from retail when the endgame began. For scale: 60 of the 82 stood above 160,
and in the week before only 3 of 62 such functions had been matched by anyone.

## From a finished source to a task
`h2mb/carve.py` cuts the function out of the finished file, with

- the notes above it,
- every helper, type, macro and declaration in the file that nothing else uses and that was not there yet when the endgame began,
- size checks of the types that go,
- every comment in any other file that names the function's address (the lines stay, so nothing else moves).

What stays is a comment with the signature. The rest of the program is the finished one. That makes the cold track easier in one way than the
original work was: types and callees around the function are right. It is harder in another: there is no earlier attempt to look at.

The warm track is the source of the day the endgame began, with all other open functions still open. Only the notes about the function are gone.

## The judge
A score is a build of the function's surroundings with link-time code generation (the project's own `check.py --fast`), so it takes seconds, not
minutes. For a few functions that is not enough of the program to give the known solution its bytes. Calibration finds the cheapest level that does, and for the warm track the one
that gives the start its historical score: 0, the reduced image; 1, the same with all callers and callees; 2, the whole game.

| Number | Meaning |
| --- | --- |
| score | instructions that differ position by position, plus the difference in length: the project's own number. One extra instruction early on makes it large |
| aligned | rows that differ once both listings are aligned (registers, stack slots and called functions count, names of data do not) |
| operations | operations that one side has and the other lacks, whatever registers and slots they use |

The best version is the one with the smallest `aligned`. A match is confirmed by a build of the whole game: every function that matched before must
still match.

**progress** on the cold track is 1 - aligned / retail's instructions, on the warm track 1 - aligned / the start's aligned. It is a rough
measure. The last instruction can take longer than the first thousand.

## The referee and the box
`h2mb/referee.py` runs outside the box. It owns a private copy of a reference tree and brings the workspace's changed files into it for each build. It counts builds
and time, and the wait for the compiler does not count. `events.jsonl` in a run's folder records every call; `transcript.jsonl` is the model program's own output.

`h2mb/box.py` starts each shell command with bubblewrap: no network, a private /tmp, the system's programs read-only, the workspace at /work.

`h2mb/rules.py` refuses files with includes that leave the workspace and with code that is not C++ (inline assembly, emitted bytes, naked functions, code
segments). Paths of the host are cut out of everything that a model reads.

## Fair comparisons
- Compare runs with the same track, the same tools and the same budget.
- One run says little. Use `--repeat 3` for tasks near a model's limit.
- Look at tokens as well as solved tasks: a model may win by patience alone.
- A model that stops without submitting is told to go on. Three stops in a row without a tool call end its run.
- A run that the service ended (a usage limit, a login, a crash) is marked broken, counts nowhere and is repeated by the same command.
- Codex is started in its own read-only sandbox, but its note about that is switched off: a model took it for the benchmark's workspace and
  gave up. The built-in instructions of Claude Code and Codex are replaced by the benchmark's, so that all models start from the same text.
- The `backend` tool looks at the reduced image (level 0). For the few tasks with a higher level its numbers can differ from `score`: `score` is right.
- Name the model. `codex:default` means whatever its maker serves that day.
- Tasks marked "needs the real SDK" and warm tasks whose start already matches are left out on a machine with a substitute SDK. Name the toolchain with your results.
- Say when a model's training data ends. The solutions are public since 2026-12.

## A new runner
A runner is a function in `h2mb/runners.py`. It starts the model with `prompts.SYSTEM` and `prompts.task_text(ref)`, gives it the tools of `ref.tools()`, and returns its token use.
A program that speaks the Model Context Protocol gets them through `h2mb/mcp.py`; its own tools must be off, and a tool of its own that it uses all the same must
be recorded with `ref.event('escape', ...)`.
