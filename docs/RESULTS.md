# Results

**Withdrawn on 24 December 2026, being repeated.** Old working notes about the task's function were still in the workspace for four of the twelve functions
(`0x19c7e0`, `0xd7b80`, `0xf8eb0`, `0x206090`). For `0x19c7e0` they describe the solution, so that function counts for no model. The table below is wrong until this note is gone.

## 24 December 2026: `lite`, `cold`, `core`

Twelve functions, one attempt each, at most 60 builds and 30 minutes per attempt (the compiler's own time not counted). Every model ran at its maker's
default effort; for `gpt-6.1-sol` that is "low". Claude Code 2.1.357, Codex CLI 0.164.0, substitute SDK.

| Model | Solved | Clean | Progress | Builds per task | Minutes per task | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 5.6 | 3 of 12 | 3 | 86% | 50 | 5 | 379,295 |
| Claude Opus 5.5 | 2 of 12 | 2 | 81% | 48 | 7 | 455,113 |
| GPT-6.1-Sol | 2 of 12 | 2 | 81% | 50 | 7 | 222,569 |

Each solved function was confirmed by a build of the whole game in which no other function stopped matching. No run left the box.

Instructions still wrong at the end, once the listings are aligned (in brackets: progress):

| Function | Bytes | Instructions | Opus 5.6 | Opus 5.5 | GPT-6.1-Sol |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0x146a20` | 146 | 39 | solved | solved | solved |
| `0x318a90` | 255 | 83 | 2 (98%) | 2 (98%) | 2 (98%) |
| `0x19c7e0` | 393 | 134 | solved | solved | solved |
| `0x22c0d0` | 424 | 158 | 17 (89%) | 17 (89%) | 17 (89%) |
| `0x30ed40` | 746 | 264 | 113 (57%) | 118 (55%) | 98 (63%) |
| `0x1e1a00` | 980 | 283 | 6 (98%) | 8 (97%) | 14 (95%) |
| `0x156090` | 1,098 | 291 | 19 (93%) | 29 (90%) | 21 (93%) |
| `0x1fe620` | 1,861 | 467 | 3 (99%) | 11 (98%) | 11 (98%) |
| `0xd7b80` | 1,880 | 533 | **solved** | 85 (84%) | 78 (85%) |
| `0x259430` | 2,396 | 618 | 28 (95%) | 190 (69%) | 159 (74%) |
| `0xf8eb0` | 4,682 | 1,055 | 470 (55%) | 485 (54%) | 504 (52%) |
| `0x206090` | 6,238 | 1,455 | 799 (45%) | 902 (38%) | 1,157 (20%) |

### What it shows

- **Opus 5.6 is ahead of Opus 5.5.** It ended closer to retail on 8 functions, level on 4, and behind on none, with fewer output tokens.
- **Opus 5.6 is probably ahead of GPT-6.1-Sol as it was run here:** closer on 7, level on 4, behind on 1. GPT-6.1-Sol ran at low effort and wrote far fewer
  tokens.
- **Opus 5.5 and GPT-6.1-Sol cannot be told apart** by this test: 3 closer, 5 level, 4 behind.
- **The last few instructions are the hard part.** On most functions of up to 2 KB all three got more than 80% of the way and then stuck.
- On `0x22c0d0` three different sources ended at exactly the same distance.

### What it does not show

- **One attempt per function says little about a single function.** The number of solved functions (3, 2, 2) is too small to rank anyone.
- **Builds were the limit, not time.** Of the 29 unsolved attempts 17 used all 60 builds and the others at least 47, after 3 to 16 of 30 minutes. The
  standard limit is 200 builds.
- **`cold` starts from the finished source.** Shared classes and helpers that people and models found during the endgame are already there, so some of these functions
  are easier here than they were in history. The `warm` track does not have that advantage. Nobody has run it yet, nor the `full` tool set.
- The distance was counted with a small fault while the models ran: constants that look like addresses counted as wrong and were marked so in the
  side by side view, for all models alike. The numbers above were measured again without it. The score that decides about a match was not affected.

Transcripts are not published, because they hold disassembled game code.
