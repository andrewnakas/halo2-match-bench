# halo2-match-bench

Can an AI model write C++ that a 2003 compiler turns into **exactly** the bytes of a function in a shipped game?

The tasks are the hardest functions of the
[Halo 2 decompilation](https://github.com/kirklandsig/halo2-decompiled): the last 82 game functions and the last 21 functions of its physics
library, the ones that had resisted people and models for weeks. All of them have been solved, so every task is known to be possible. The grade
needs no opinion: the bytes are equal or they are not.

**This repository holds no game code, no game data, and no Microsoft files.** You need a clone of the decompilation, your own copy of the
game and the compiler. See [Set-up](#set-up).

## Thank you, Kirk!

**A huge thank you to Kirk ([@kirklandsig](https://github.com/kirklandsig)).** This benchmark exists because of the
[Halo 2 decompilation](https://github.com/kirklandsig/halo2-decompiled), and the decompilation exists because of Kirk.

They showed that a game built with link-time code generation can be matched at all. From the first commit on 1 October 2026 to the last matched function on 23 December, Kirk
or their agents committed on every single one of the 84 days: 38,850 commits. Their side checked and merged all 2,027 pull requests, 950 of them from other people,
half of those in less than an hour and a half. Every match was checked again on every build. Eighteen of us had the luck to work with a maintainer like that.

The judge in this benchmark is Kirk's own check, and the source around every task is the work of that project. Thank you for starting it, for keeping it open to everyone, and
for the patience with all of us and our agents.

Thanks as well to everyone who matched, measured and fixed along the way: [the community](https://github.com/kirklandsig/halo2-decompiled#the-community).

## A task

A model gets the whole source of the game except one function. It sees that function's retail disassembly, writes C++, builds it and
compares. It ends when the bytes match, when it gives up, or when its budget is used up: 200 builds and 120 minutes unless you say otherwise. The
compiler's own time does not count, so a slow machine or a slow function costs the model nothing.

| Track | What the model starts from |
| --- | --- |
| `cold` | the finished source without the function: write it from the disassembly. Shared classes found in the endgame are there, so some are easier than in history |
| `warm` | the whole source as it stood when the endgame began, with the old, wrong version of the function: repair it or write it anew |

| Tools | What the model may use |
| --- | --- |
| `core` | disassembly, build and score, side by side diff, up to 60 variants in one call, files, a shell |
| `full` | also the compiler's own decisions (register priorities, what-if tests) and [a guide](guides/RULES.md) to how it decides |
| `expert` | a harness with everything that helped to finish the project: [see below](#the-expert-harness) |

Running a model on both tool sets shows what the tools are worth to it.

## What is measured

- **solved**: the function matches byte for byte, and in a build of the whole game no other function stopped matching.
- **clean**: solved without a form that only steers the compiler, by the project's own rules.
- **progress**: for what was not solved, the share of the way that was covered.
- builds, minutes and tokens per solved function.

## First results

`lite` (12 functions), `core`, one attempt each with 60 builds and 30 minutes, 24 December 2026:

| Model | `warm` solved | `warm` progress | `cold` solved | `cold` progress |
| --- | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | 3 of 12 | 64% | 2 of 12 | 87% |
| Claude Opus 5.5 | 0 of 12 | 42% | 2 of 12 | 79% |
| GPT-6.1-Sol (low effort, its default) | 0 of 12 | 47% | 2 of 12 | 82% |

This is a first look, not a ranking. The benchmark was written with Claude Opus 5.6, one of the models in the table. [All numbers, and their limits](docs/RESULTS.md).

## Why the result can be trusted

- **Every model has the same tools and the same text.** Programs such as Claude Code or Codex run with their own tools switched off.
- **The answers are out of reach.** Commands run in a box without network and without any other file of the machine. The game file, the compiler and
  the known solutions stay with a referee process outside it.
- **Hints are cut out.** With the function go its notes, the helpers and types that only it uses, every working note between it and the function before
  it, and every comment elsewhere that names it, with all the lines of its block. Notes about other functions stay.
- **Tricks are refused.** Inline assembly, raw bytes and includes from outside are not even built.
- **Every task is checked.** `calibrate` puts the known solution through the same judge: it must score 0.

One limit remains. The solutions have been public since December 2026. A model trained later may remember them, so compare such models with care
and look at how they got there: every run keeps its full transcript.

## Set-up

You need Linux with Wine, bubblewrap (`bwrap`), Python 3.11 with `capstone`, and about 1 GB of disk.

1. Clone the decompilation and set it up as [its README](https://github.com/kirklandsig/halo2-decompiled#build-and-check) says, with
   your own copy of the game and the compiler.
2. Copy `bench.example.toml` to `bench.toml` and fill in the paths.
3. Build the reference trees and check the tasks:

   ```
   python -m h2mb prepare        # three builds of the whole game, some minutes each
   python -m h2mb calibrate      # the known solutions must score 0; about an hour, needed once per compiler set-up
   ```

## The expert harness

`--tools expert` is not a fair test of a bare model. It is the opposite: everything that helped to finish the real project, arranged so that a model spends its tokens on thinking.

**What it brings, on the twelve functions of `lite`:** from scratch, Claude Opus 5.6 solved **6 of 12** with it, against 2 with `core`, for $48.00 against $27.72. When it had to repair an older version it
solved 2 against 3 and cost more than twice as much, so there it did not help. The small Claude Haiku 5.5 came closer on 14 of 24 tasks but solved no more than before (1 of 24). One attempt per task:
[the numbers and their limits](docs/RESULTS.md).

- **Starter kit.** The first message holds what a model otherwise collects in a dozen calls: the retail listing with the names of the fields behind the offsets, every callee and global,
  the helpers that the function was probably written with (from statistics over all matched functions), the part of each type that retail touches, and the source of the four matched
  functions that are most like it. On 100 matched functions, each hidden from its own kit, it held 83 % of the program's names that the real source uses.
- **What the shape says.** Several exits, a loop that counts down, a chain of jumps: the kit says how often such code came from which source, counted over the matched functions. A
  function without a result that has several `ret` has no `return` in its source in 81 % of cases.
- **`search`** tries thousands of versions without a model: other shapes (one exit or many, nested or joined tests, a common end once or twice), values read again or named, helpers in place
  of what they do, flags in their three spellings, widths, orders, and all mixtures of the model's own ideas. It learns which kinds of edit bring something in this function. It also starts by
  itself: before the first model when a version is given that is near, between two sessions, and before a submission when time is left.
- **Many versions at once.** `try_files` compiles up to 240 versions in one link in about half a minute, also when they bring helper functions of their own.
- **Free duplicates.** A version that gives code seen before costs no build. In our first campaign that was more than half of all builds.
- **`diagnose`** names the kind of difference that is left (calls, shape, operations, stack, registers, order) and brings the guide's chapter on it. **`examples`** shows matched source with
  the same instructions, **`history`** lists what was tried. A compile error about a name says where the name is declared.
- **Every match is checked at once** in a build of the whole game, and the model hears what it broke while it can still repair it.
- **Short sessions.** Before the conversation gets long, the model writes down what it learned and goes on with a fresh memory: its notes, the best version and what is known about it.
- **Teams.** `claude:SMALL+claude:LARGE` lets a cheap model begin, and a strong one go on only if there is no match yet.
- **[The guide](guides/EXPERT.md)** says which tool to use when, and what each kind of difference means.

`search`, the one-link `try_files` and the backend tools of `full` need programs that are not in this repository; `bench.toml` names them. Without them the rest works, and `try_files` builds one
version after the other. The numbers in [docs/RESULTS.md](docs/RESULTS.md) were measured with them.

## Running a model

```
python -m h2mb run claude:claude-opus-5-6 lite                      # Claude Code, on its own login
python -m h2mb run codex:default lite --track warm                  # OpenAI's Codex
python -m h2mb run gemini:default lite                              # Gemini CLI
python -m h2mb run opencode:PROVIDER/MODEL lite                     # opencode, also with local models
python -m h2mb run gpt lite --tools full                            # any chat completions service named in bench.toml
python -m h2mb report --tasks
```

`lite` is twelve tasks from small to very large, `hard` the 25 that were farthest from a match. `game`, `havok` and `all` are the full sets, and single addresses work too. A run that stops can
be started again: tasks with a result are left out. `python -m h2mb play 318a90` lets you try a task yourself.

The Claude and Codex runners have been used for real. The API runner is tested against a fake service. The Gemini and opencode runners are written from their
documentation and still wait for their first real run.

A run of one task can use millions of tokens. Start with `lite`, and lower `--builds` and `--minutes` for a first look.

## More

- [docs/DESIGN.md](docs/DESIGN.md): how a task is made, how the judge works, what the numbers mean
- [PROVENANCE.md](PROVENANCE.md): what is in here and what must never be
- [tasks/tasks.json](tasks/tasks.json): the tasks

License: GPL-3.0-or-later. Not affiliated with Microsoft, Bungie or 343 Industries.
