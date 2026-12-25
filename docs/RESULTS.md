# Results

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
