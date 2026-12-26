# Results

## 26 December 2026: `lite` with the expert harness

The same twelve functions, again one attempt each with at most 60 builds and 30 minutes, now with `--tools expert`. An attempt also ended after an hour on the clock (`--wall 60`), with the
compiler's and the search's own time counted; the `core` attempts had no such limit. Claude Code 2.1.357, substitute SDK. The `core` rows of Opus 5.6
are the attempts of 24 December; those of Haiku 5.5 were made for this comparison.

### `warm`

| Model | Tools | Solved | Clean | Progress | Builds per task | Output tokens | List price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | `core` | 3 of 12 | 3 | 64% | 58 | 302,089 | $22.89 |
| Claude Opus 5.6 | `expert` | 2 of 12 | 2 | 65% | 39 | 759,542 | $52.66 |
| Claude Haiku 5.5 | `core` | 0 of 12 | 0 | 17% | 20 | 398,383 | $0.59 |
| Claude Haiku 5.5 | `expert` | 0 of 12 | 0 | 24% | 7 | 363,302 | $0.61 |

Instructions still wrong at the end:

| Function | Bytes | Opus 5.6 `core` | Opus 5.6 `expert` | Haiku 5.5 `core` | Haiku 5.5 `expert` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0x146a20` | 146 | **solved** | **solved** | 2 | 2 |
| `0x318a90` | 255 | 2 | 2 | 2 | 2 |
| `0x19c7e0` | 393 | **solved** | **solved** | 6 | 6 |
| `0x22c0d0` | 424 | 17 | 11 | 78 | 86 |
| `0x30ed40` | 746 | **solved** | 85 | 123 | 101 |
| `0x1e1a00` | 980 | 6 | 6 | 6 | 6 |
| `0x156090` | 1,098 | 26 | 16 | 128 | 71 |
| `0x1fe620` | 1,861 | 127 | 10 | 323 | 306 |
| `0xd7b80` | 1,880 | 11 | 13 | 91 | 82 |
| `0x259430` | 2,396 | 106 | 92 | 139 | 118 |
| `0xf8eb0` | 4,682 | 533 | 307 | 832 | 812 |
| `0x206090` | 6,238 | 809 | 841 | 1,310 | 1,211 |

### `cold`

| Model | Tools | Solved | Clean | Progress | Builds per task | Output tokens | List price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | `core` | 2 of 12 | 2 | 87% | 50 | 385,583 | $27.72 |
| Claude Opus 5.6 | `expert` | 6 of 12 | 6 | 89% | 30 | 664,433 | $48.00 |
| Claude Haiku 5.5 | `core` | 1 of 12 | 1 | 37% | 15 | 709,572 | $1.94 |
| Claude Haiku 5.5 | `expert` | 1 of 12 | 1 | 41% | 10 | 728,907 | $2.05 |

Instructions still wrong at the end:

| Function | Bytes | Opus 5.6 `core` | Opus 5.6 `expert` | Haiku 5.5 `core` | Haiku 5.5 `expert` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0x146a20` | 146 | **solved** | **solved** | **solved** | **solved** |
| `0x318a90` | 255 | 2 | **solved** | 19 | 2 |
| `0x19c7e0` | 393 | **solved** | **solved** | 17 | 48 |
| `0x22c0d0` | 424 | 17 | **solved** | 173 | 162 |
| `0x30ed40` | 746 | 118 | 60 | 229 | 235 |
| `0x1e1a00` | 980 | 6 | 8 | 135 | 93 |
| `0x156090` | 1,098 | 19 | 25 | 65 | 96 |
| `0x1fe620` | 1,861 | 3 | **solved** | 432 | 371 |
| `0xd7b80` | 1,880 | matches, but breaks others | **solved** | 517 | 260 |
| `0x259430` | 2,396 | 28 | 144 | 523 | 908 |
| `0xf8eb0` | 4,682 | 393 | 300 | 1,006 | 962 |
| `0x206090` | 6,238 | 630 | 738 | 1,452 | 1,449 |

"Closer" compares the instructions that were still wrong at the end; a solved function counts as closest.

### What it shows

- **From scratch, the harness helped Opus 5.6 clearly.** It solved six functions, against two with the bare tools: the four new ones are `0x318a90`, `0x22c0d0`, `0x1fe620` and `0xd7b80`. All six are clean.
  The runs cost more ($48.00 against $27.72), but less for each solved function ($8.00 against $13.86).
- **On the older versions it did not.** Opus 5.6 solved two with it and three without. It came closer on five functions, was level on four and behind on three, and the runs cost more than twice as much
  ($52.66 against $22.89).
- **`0x30ed40` shows a weakness of the short sessions.** With `core`, Opus 5.6 solved it by changing two things at every place at once. With `expert` it had found one of them, but each session handed the
  other half to the next one in its notes, and it ended at 85.
- **It did not save tokens.** Every pair of rows above has the higher price with `expert`, and Opus 5.6 wrote 1.7 times (`cold`) and 2.5 times (`warm`) as many tokens. The only saving is Opus 5.6's lower price for
  each solved function on `cold`.
- **A small model came closer, but solved no more.** Haiku 5.5 ended closer on 14 of 24 tasks, level on 5 and behind on 5, at about the same price (17 cents a task from scratch, 5 cents on the older
  versions). It still solved only the smallest function. Better tools do not replace the reading of a function as a whole.
- **Time on the clock was the tightest limit.** All six unsolved `cold` attempts of Opus 5.6 ended at the hour, with 9 to 24 of their 30 minutes used and, but for one, builds to spare. Compiling and searching
  took the rest.

### What it does not show

- **One attempt per function, twelve functions.** A single function can go either way: `0x259430` ended at 28 wrong instructions with `core` and at 144 with `expert`.
- **Builds are not comparable between the two tool sets.** `expert` compiles up to 240 versions in one call, gives builds back for code that was seen before, and searches without a model. Compare
  what was solved, the tokens and the price.
- **The harness knows this kind of function well.** Its guide and its search moves come from the campaign in which these very functions were solved. They hold rules about the compiler and no
  solution or hint for a single function, but a harness made without that experience would be worse. For the two functions of the physics library
  (`0x318a90`, `0x30ed40`) the search also weighs its kinds of edits by how often each has helped in all earlier searches, those of the campaign included. It was tuned on twelve other functions
  (`sets/dev.txt`) and then frozen.
- **"Clean" means that the project's own check finds no form that only steers the compiler.** For `0x1fe620` and `0x318a90` the model put code in a forced inline helper; the project's source has
  such helpers in 574 files.
- **The search runs on programs of the author's machine** that are not in this repository. Without them the harness has the kit, the guide, `diagnose`, `examples`, `history` and the short sessions,
  but no `search`, and `try_files` builds one version after the other. That smaller harness has not been measured.

### How these numbers came about

The harness was frozen before the first attempt. One change followed: on `warm`, it measured the given version from a tree that still held the old working notes about the function and then wrote that
file back into the workspace, so the model could read them. The first six `warm` attempts of Haiku 5.5 were void for that and were run again from zero after the fix. No `warm` attempt of Opus 5.6 had begun, and `cold` was not
affected. The transcripts of all 48 attempts were searched for the removed notes: none was seen by a model. In two of them a line that the model had written itself is
word for word one of those notes (such as "whether two pairs hold the same bodies"); the transcripts show that it wrote the line before any tool showed it, after comments of the same form on related
functions.

## 24 December 2026: `lite`, `core`, both tracks

Twelve functions, one attempt each per track, at most 60 builds and 30 minutes per attempt (the compiler's own time not counted). Every model ran at its maker's
default effort; for `gpt-6.1-sol` that is "low". Claude Code 2.1.357, Codex CLI 0.164.0, substitute SDK. 72 attempts, no escape from the box.

### `warm`: repair the version that stood when the endgame began

| Model | Solved | Clean | Progress | Builds per task | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | 3 of 12 | 3 | 64% | 58 | 302,089 |
| Claude Opus 5.5 | 0 of 12 | 0 | 42% | 52 | 380,688 |
| GPT-6.1-Sol | 0 of 12 | 0 | 47% | 60 | 176,625 |

Instructions still wrong at the end, once the listings are aligned (in brackets: the share of the start's difference that is gone):

| Function | Bytes | Wrong at the start | Opus 5.6 | Opus 5.5 | GPT-6.1-Sol |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0x146a20` | 146 | 4 | **solved** | 1 (75%) | 1 (75%) |
| `0x318a90` | 255 | 2 | 2 (0%) | 2 (0%) | 2 (0%) |
| `0x19c7e0` | 393 | 17 | **solved** | 6 (65%) | 6 (65%) |
| `0x22c0d0` | 424 | 92 | 17 (82%) | 18 (80%) | 19 (79%) |
| `0x30ed40` | 746 | 125 | **solved** | 111 (11%) | 103 (18%) |
| `0x1e1a00` | 980 | 13 | 6 (54%) | 6 (54%) | 6 (54%) |
| `0x156090` | 1,098 | 159 | 26 (84%) | 24 (85%) | 46 (71%) |
| `0x1fe620` | 1,861 | 323 | 127 (61%) | 127 (61%) | 124 (62%) |
| `0xd7b80` | 1,880 | 92 | 11 (88%) | 43 (53%) | 36 (61%) |
| `0x259430` | 2,396 | 139 | 106 (24%) | 132 (5%) | 123 (12%) |
| `0xf8eb0` | 4,682 | 832 | 533 (36%) | 728 (12%) | 596 (28%) |
| `0x206090` | 6,238 | 1,311 | 809 (38%) | 1,208 (8%) | 817 (38%) |

### `cold`: write the function from the disassembly, in the finished source

| Model | Solved | Clean | Progress | Builds per task | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | 2 of 12 | 2 | 87% | 50 | 385,583 |
| Claude Opus 5.5 | 2 of 12 | 2 | 79% | 47 | 442,122 |
| GPT-6.1-Sol | 2 of 12 | 2 | 82% | 50 | 248,768 |

Instructions still wrong at the end (in brackets: the share of retail's instructions that are in place):

| Function | Bytes | Instructions | Opus 5.6 | Opus 5.5 | GPT-6.1-Sol |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0x146a20` | 146 | 39 | **solved** | **solved** | **solved** |
| `0x318a90` | 255 | 83 | 2 (98%) | 2 (98%) | 2 (98%) |
| `0x19c7e0` | 393 | 134 | **solved** | **solved** | **solved** |
| `0x22c0d0` | 424 | 158 | 17 (89%) | 17 (89%) | 17 (89%) |
| `0x30ed40` | 746 | 264 | 118 (55%) | 87 (67%) | 120 (55%) |
| `0x1e1a00` | 980 | 283 | 6 (98%) | 8 (97%) | 14 (95%) |
| `0x156090` | 1,098 | 291 | 19 (93%) | 29 (90%) | 21 (93%) |
| `0x1fe620` | 1,861 | 467 | 3 (99%) | 11 (98%) | 11 (98%) |
| `0xd7b80` | 1,880 | 533 | matches, but breaks 2 others | 88 (83%) | 59 (89%) |
| `0x259430` | 2,396 | 618 | 28 (95%) | 190 (69%) | 159 (74%) |
| `0xf8eb0` | 4,682 | 1,055 | 393 (63%) | 669 (37%) | 560 (47%) |
| `0x206090` | 6,238 | 1,455 | 630 (57%) | 1,091 (25%) | 817 (44%) |

"Solved" means that the function matches byte for byte and that in a build of the whole game no other function stopped matching. Opus 5.6 did find the bytes of
`0xd7b80`, but it moved a neighbouring function into another file for that, and two other functions broke. That does not count.

### What it shows

- **Opus 5.6 is ahead.** Over both tracks it ended closer to retail than Opus 5.5 on 15 of 24 tasks, level on 7 and behind on 2; against GPT-6.1-Sol it was closer on 17, level on
  6, behind on 1. On `warm` it is the only model that solved anything.
- **GPT-6.1-Sol is slightly ahead of Opus 5.5:** closer on 11 tasks, level on 9, behind on 4, at low effort and with far fewer tokens. Neither solved more than the other.
- **`warm` tells models apart better than `cold`.** On `cold` the easy functions fall to every model and the solved count is the same for all three.
- **The last few instructions are the hard part.** 27 of the 63 unsolved attempts ended with 20 or fewer wrong instructions.

### What it does not show

- **One attempt per function says little about a single function,** and twelve functions are few. This is a first look, not a ranking.
- **Builds were the limit, not time.** 35 of the 63 unsolved attempts used all 60 builds and the others at least 39, after 2 to 14 of 30 minutes. The standard limit is 200 builds.
- **`cold` starts from the finished source.** Shared classes and helpers that were found during the endgame are already there, so some functions are easier than they were in history.
- Nobody has run the `full` tool set yet.

### Who made this

The benchmark was written with Claude Code running Claude Opus 5.6, one of the models tested here, and many of these functions were first matched with the help of Claude models.
Every model gets the same text, tools and limits, and the grade is a comparison of bytes. Still, you should know it, and runs by others are welcome.

### How these numbers came about

A first `cold` run on the same day was partly void: old working notes about the task's function had been left in the workspace of seven functions, and for `0x19c7e0` they
described the solution. The clean-up was made strict and checked on all 103 functions in both tracks, and those seven were run again for every model. The other five `cold`
functions (`0x22c0d0`, `0x1e1a00`, `0x156090`, `0x1fe620`, `0x259430`) are from the first run, because their workspaces are the same to the last byte. While those five ran, the side by
side view still marked some equal constants as different, for all models alike; their distances were measured again. For all 72 attempts the transcripts were searched for lines that the
clean-up removes: none of the notes was seen by a model.

Transcripts are not published, because they hold disassembled game code.
