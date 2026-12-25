# How to match a function: the expert's guide

Written from about 13,000 matched functions of this program, and from the ones that took longest. Compiler: Visual C++ 7.1. Facts marked (measured) come from traced
compiles. RULES.md beside this file is the short list of compiler rules; this file says what to do, in which order, and with which tool.

## The way of working

1. **Read before you write.** `asm`, then the types, the helpers and the functions around it. Most big jumps came from reading a function as a whole, with the right
   types and the program's own helpers. Few came from editing an old, wrong version. If the version you were given is far off (more than a third of the rows differ), write
   the function anew from the disassembly and compare the two.
2. **Use what the program has.** `grep` the headers for a helper that does each small job: getting a record by index, testing a flag, dot and cross products, a loop over
   objects. The original called the same helper everywhere. Code that writes a helper's work out by hand has other operations, other numbers and another order.
3. **score, then diagnose.** Work on the first kind of difference that `diagnose` names: calls, operations, stack, registers, order. A later kind often repairs itself
   when an earlier one is right. Do not touch registers while operations are missing.
4. **Do not try small things one by one.** Collect 8 to 20 rewrites of single places that mean the same, and give them to `search` as `ideas` in one message. It tries each alone, then
   pairs and triples (most matches need two or three edits together), then its own edits: one exit or many, nested or joined tests, a common end once or twice, a value read again or
   named, helpers for what they do, widths, orders. Once it needed four of those at the same time, and found them in three minutes. For changes that are no plain replacement, write a Python script that makes
   whole files in /work/variants and measure them with one `try_files`.
5. **Do not repeat yourself.** More than half of all builds of earlier runs gave code that had been seen before. Those are free here, but they tell you something: that edit
   does not reach the compiler's decision. `history` lists the different codes. After three batches without a new best, change the kind of idea, not the spelling.
6. **Look at `aligned` and `operations`, not at `score`.** The score counts every row behind one inserted instruction as wrong. 200 can be one missing instruction.
7. **Keep notes** in /work/NOTES.md: the best version, what was tried, what each kind of edit did. When you come back to it, read the notes, not the old output.
8. **At the end:** `check_all` when a header, another function or another file changed, or when a function moved. A match that breaks another function does not count.

## Which tool when

| You want to know | Tool | Cost |
| --- | --- | --- |
| what retail does | `asm`, `asm ADDRESS` for a callee or a matched relative | free |
| how far you are | `score`; many versions at once: `try_files` | 1 build each; free if the code was seen before |
| what kind of difference is left | `diagnose` | free |
| the rows | `diff`, with start and end for one region | free |
| which value lives in which register, retail against yours | `backend webs` | 1 build |
| why a value got its register | `backend trace` | 1 build |
| which single decision of the compiler would repair it | `backend whatif` (narrow it with --kind and --grep) | 1 build, slow |
| whether some mixture of small rewrites matches | `search` with `ideas` | free, some minutes |
| how matched functions write the same instructions | `examples` | free |
| what was tried | `history` | free |
| whether other functions still match | `check_all` | 3 builds |

`webs`, `trace` and `whatif` are for the end, when operations and calls are right. `whatif` finds the cause, not the cure: you still need source that makes the
compiler decide so.

## Calls and inlining

The compiler expands a call when its cost is under a limit (measured):

- cost = bytes of the callee's own code, less 4 for each SSE or x87 instruction, less 1, less 2 for each argument (5 for a constant or an address), less 10 if it has no
  branch and no call.
- That is weighed by how often the place runs. Code in a branch counts less, in a loop more. **Code after a `for` loop counts five times, after a `while` or `do` loop once.**
- Named locals, casts, blocks and `if` against `?:` do not change the cost.

**Retail calls, yours expands:** the place counts too much or the callee is too cheap. Is there a `for` loop before it that should be a `while`? Is the callee's body
complete (an `assert`, a second case, a wider type)? Does the call stand in a branch in retail?

**Yours calls, retail expands:** the reverse. Write a `for`, take the call out of a branch, or use the program's own small helper. If retail shows the callee's body with
one of its arguments already folded, it was expanded with a constant.

**One site called and one expanded, same callee:** the two places have different weights. Look at the loop kind and the branch, not at the callee.

**The callee's declaration shows at the call:** a caller that keeps a value in ecx, edx or an xmm register across the call knew what the callee writes: the callee is not
`inline`. A caller that reloads such a register although the callee never writes it: the callee is `inline`, but was not expanded.

**Arguments in other registers than retail:** with link-time code generation the callee's body and the order of its parameters decide. Repair the callee.

## Operations

Rows that only one side has. Read them as a sentence: what does retail compute that yours does not?

- **Retail loads a field again, yours keeps it:** there is a store or a call between the two in the source that might change it, or the field is read through a helper
  (`get_x()`) or an index (`pool[i].x`) each time and not through a local. Accessor functions on the record have been the largest single gain more than once.
- **Yours loads it again, retail keeps it:** name the value in a local, or read it before the store.
- **A test too many or too few:** `if (p)` in an expanded helper or a constructor; `placement new` tests its pointer; a range check of a `switch`; a loop's first test, which
  the compiler drops only when it knows the start value.
- **movsx, movzx, and, cwde:** a type is too wide or too narrow. `short` and `long` indexes give different code; a `bool` that comes from a call is tested as a byte.
- **A comparison the other way round:** `a < b` against `b > a`; `x != NONE` against `x == NONE` with the arms exchanged.
- **Extra zeros and stores:** a record that is cleared by its constructor, by `memset`, or by an initialiser `= { 0 }`: three different codes.
- **x87 against SSE:** `real` locals against intermediate `double`; a value returned from a function comes in st(0).
- **push/pop of esi, edi, ebx in another place:** a value lives longer in one of the versions. That is a register matter: see below.

## Shape

What the code looks like is not how it was written. These figures were counted over the matched functions of this program (40 to 1,500 bytes; for loops, those with one loop). The
starter kit names the ones that apply to your function.

| In retail | In the source |
| --- | --- |
| several `ret`, no return value | no `return` at all in 81 % of 819 functions: the compiler copied the common end. if / else, or one condition with &&, and the common end once |
| several `ret`, a value is returned | one single `return` in 75 % of 2,011 functions, and then in 92 % a result variable that the branches set |
| a loop with its test at the end and once before it | `for` 57 %, `while` 38 %, `do` 5 % |
| a loop with its test only at the end | still `for` in 70 %, `do` 15 %, `while` 14 %: the compiler knew that the first test is true |
| a loop that jumps back without a test | `while` 76 %, `for` 19 % |
| a loop that counts down to its test | two of three count up in the source |
| a jump table; a chain of `sub`/`dec` and `je` | `switch` in 94 % and 92 % |
| `cmp`, `je`, `cmp`, `je` | an `if` with \|\| or an else-if chain in 86 % |
| `neg`, `sbb` | `x ? a : b` |
| `xor`, `and`, `xor` | a computed value that is put into a bit field |
| the same few instructions before two exits | written once in the source |

So write early returns only if nothing else fits. If your version has a `jmp` where retail has a second copy of the end, or the reverse, change the shape first: everything behind it moves.

## Stack

The frame is packed by fixed rules (measured). Declaration order, names and the order of first use do not count.

1. Objects are packed by size, small ones first. Within a size: the one with more references first (every reference counts one, loops do not count more); with equal counts:
   the one whose last reference comes first.
2. An object takes the most recently made slot that holds nothing alive at the same time and is large enough; otherwise it gets a new slot.
3. A spilled value may use the home of a parameter that is no longer needed.

So: **a frame that is too large** means that two objects live at the same time in yours and not in retail: put them into blocks `{ }` of their own, or use one variable for
both jobs. **Two slots exchanged** means one reference more or less, often in a helper that got a pointer or a copy. **4 bytes too many** is usually one more spilled value:
look at the registers first.

## Registers

**esi, edi, ebx, ebp (values that live across calls):**

- Every use adds to a value's priority; a use in a loop counts about three times, in a loop within a loop nine times. The highest priority takes the first free of esi, edi, ebx.
- With equal priority the value that spans fewer blocks wins; then the one that is defined earlier.
- A second name for the same value (`long t = a;`) changes nothing: copies are dropped before.

**Two values exchanged:** find both with `webs`, look at their priorities with `trace`. Give one of them one use more or fewer: read a field again in place of a local, take
a test into the loop's condition, let a helper take the record and not its field, or exchange which of two loop counters is stepped first.

**eax, ecx, edx (short lives):** handed out in turn, eax, ecx, edx. A use as `this` or a return value does not take a turn. If from some row on all of them are one step off,
the cause is **one short-lived value more or less before that row**, never the row itself: a value that is named against one that is not, an argument passed by address.

**xmm registers:** not in turn; each value takes the lowest free one. The right operand of an operation is worked out first.

## Order

The same rows in another place.

- **Operands of + and * exchanged** (`fld a; fadd b` against `fld b; fadd a`): writing `b + a` rarely helps. The compiler sorts operands by numbers that it gave to addresses
  when it first met them. `x += y` meets y first. A field at the start of a record gets its number from the pointer, other fields from an address temporary. What moves it: which
  field is read first, a pointer that is named, a helper that takes the vectors against products written by hand, the order of the parameters of that helper.
- **Two independent instructions exchanged:** the scheduler. It works through at most 81 steps at a time. A block that is right for 70 to 80 instructions and then wrong is cut
  one step off: parentheses round an x87 value or a rounding step add one.
- **A whole block in another place:** the arms of an `if` exchanged, an early `return` against a nested `if`, `break` against a second test, a `switch` against an `if` chain. The
  compiler puts the block that falls through first.
- **Everything is right but one constant or global is loaded earlier:** a named constant in the program against a literal. Look which name other functions use.

## The last twenty rows

Most attempts end here. What has worked, in this order:

1. `diagnose`, then `webs`: how many different causes are there really? Ten rows are often one value.
2. `whatif --kind` with the kind that fits. No repair by any single decision: the cause is earlier, in the expression, a type or a helper.
3. Look at **matched relatives**: functions in the same file or of the same kind with the same sequence in retail (`asm` shows any function). Copy how their source is written.
4. `search` with ideas: each local named or not, each helper written out or called, each `for` as a `while`, each index as a pointer, each field read again. Two edits that do
   nothing alone can match together, and it tries them together.
5. Read its answer: which of your ideas are in the best version? Think on in that direction and send the next ideas.
6. Leave it and write the function again from the disassembly, without looking at your version. Then compare the two region by region, and keep the better of each.

## Not allowed

Inline assembly, #pragma for one function, __declspec(noinline), volatile on globals, dead stores, unused variables, tests that are always true. They bring a match that does
not count as clean. If only such a thing helps, the real cause is still unknown: use it to find out where the difference sits, then take it out.
