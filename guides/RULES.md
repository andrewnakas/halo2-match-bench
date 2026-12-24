# How this compiler decides: rules for matching

Visual C++ 7.1 (cl 13.10.3077). Everything here was seen on traced builds or proven by matches. The rules name no function on purpose.

## Order of work
1. Read all of the retail code first: loops, exits, widths, calls, what is kept in a register and what is read again. Then write the whole function.
2. Get the operations right (operations 0), then the order (aligned 0), then registers and stack slots. A wrong operation is a wrong fact about the source.
3. If only the order of operands or register names is left, the source says the right thing. Now count, do not guess: see "Numbers".
4. Try single changes one at a time and write down what each one moves. Then combine.
5. High scores fall to a fresh reading, low ones to one small fact. Hundreds of random edits almost never match.

## Reading the source out of the code
- `mov r2, r1` where r1 is never used again, after a load that was tested: there is no local. The source reads the field again at each use.
- A value is not kept in edx or an xmm register across a call although the callee leaves it alone: the callee is `inline` in the source (its register use is not
  recorded). Kept across the call: it is an ordinary function.
- `add reg, imm; mov reg, [reg]` where one load would do: a member was passed by reference to an inline helper.
- Two copies of the same call at the end of two branches in retail: write it in both branches. One shared copy placed after the FIRST branch: the step stands in each
  branch (the compiler joins them into the first). Placed after a later one: it stands once, after the branches.
- A lookup (`pool[index & 0xffff]`) computed again after a call, or an index masked twice: the lookup is written again at each use. No kept pointer.
- Loads first and stores later in a block: the values are named locals. Load, store, load, store: assignments member by member.
- A byte stored to the stack beside each write of its register and read back after a call: two variables, not one.
- A dead comparison or a constant path that retail does not shorten: the value came through an out pointer or a helper.
- Sign or zero extension at a call shows the parameter's width. `cmp` with a sign-extended byte against -1 is a signed byte.
- Alignment nops behind a call with nothing between: code was expanded there and removed.

## Calls and inlining
- A call is expanded when its cost passes a limit that depends on its size and on how often its place runs. A branch halves the frequency; code after a `for` loop counts
  five times as often as after `while` or `do`.
- `static inline` functions keep their register use known to callers. Plain `inline` ones do not.
- With link-time code generation an internal function may take arguments in any register. If the registers at a call are wrong, the callee's own body or its parameter
  order is wrong. Argument evaluation order shows the parameter order.
- A function whose retail code takes ALL its arguments on the stack although nothing holds its address: mark it `// @retail 0x... standard`.

## Registers
- Candidates are values used across instructions: named load results, results of inline helpers, constants kept in a register, parameters. Sums and sizes that fold are not.
- A candidate's priority grows with its uses, weighted by two per loop level, and with how many other candidates share its blocks. Higher priority picks first.
- Two values in each other's registers: one of them has one use, or one neighbour, too many or too few. Common causes: a constant kept in a register, a second name for the
  same value, a field read again instead of a local, a `switch` whose cases return one by one instead of `break`.
- One-use temporaries take eax, ecx, edx in turn. A value used twice does not take part. If the scratch registers are one step off from some point on, look at the first
  instruction where they part: some value there is used once in retail and twice in yours, or the reverse.
- A constant that is first used in the entry block (`short result = 0;` at the top) forms one region. Initialised later, it is loaded again.

## Order
- Loads and stores through a plain pointer local may be reordered. Stores through an array element (`pool[i].field`) keep their order among themselves.
- The scheduler works on at most 81 steps at a time, invisible rounding steps of x87 values included. A block that is right up to a point about 70 to 80 instructions in:
  the cut is one or two steps off. A pair of parentheses round an x87 value, or a `double` parameter that is rounded inside, adds one step without code.
- A float constant may be a literal or a named read-only word (`extern real const g_...;`). The instruction is the same, but a named word is a memory value for the register
  allocator. Look which addresses other sources name.

## Numbers: operand order of sums and products
- The compiler numbers every local, parameter and temporary value, and hands the numbers out in blocks of 32 from separate pools (locals; temporaries; global
  symbols and constants; values). In a sum or product of two loads the numbers decide which comes first.
- So "the operands are swapped" usually means "the count before this point is off", not "write b * a".
- What moves the counts: writing a lookup again (+7 or so), a helper instead of written-out arithmetic (+ its parameters and locals), naming a value that is used later (0 or
  -1), a plain copy (+1), a constant in a named word (a global symbol). An inline function's locals take their numbers where it is expanded, your own where the
  function begins.
- Parameters whose argument is a constant or an address free their number for the next expansion.
- Shared helpers set the order of the arithmetic inside them: use the ones that the surrounding code uses (`vector3f_scale`, `dot3f`, `normalize3d` ..) before you write
  products by hand. Different helpers sum in different orders; retail's order tells which one it was.

## Stack
- Slots are packed by use density, then by order of creation. Two records of the same size in each other's place: another number of references, often through a callee that
  keeps an address.
- One variable for several scopes, or several variables in scopes of their own, change the frame. Opening a block after a pointer has its value also changes the order of loads.
- A named `double` local leaves an 8-byte home behind.

## Reading the `backend` tool
- `webs` first: it lists where each value lives, retail against yours, and names swaps. Only the rows with * differ.
- `trace` shows the register candidates in the order they pick (highest priority first), with name, uses, blocks and the registers still free. Find the value that `webs`
  names, then ask what would move it up or down: one use more or less, one block more or less, a longer or shorter life.
- `whatif` forces one decision at a time and ranks the results by the score. If a forced `prio` or `pick` repairs the code, the order of two candidates is the cause: change
  the uses of one of them. If a `cut` does, a value is split in retail and not in yours. If `height` or `ready` does, it is the order inside one block. If nothing does, the
  cause lies before the back end: another expression, type or helper.

## Not allowed in a solution
Inline assembly, #pragma in or round the function, __declspec(noinline), volatile on globals, dead stores, unused variables, tests that are always true, identical
branches. Fine inside a full match: the order of statements, declarations and operands, a local that is used once and names a real value, a bare block, a lookup written again.
