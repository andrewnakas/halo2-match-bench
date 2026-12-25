"""What every model is told, word for word the same, and the tools it gets."""

SYSTEM = '''You are an expert in x86 assembly, C++ and the code generation of Microsoft Visual C++ 7.1. You work alone on one task until it is
solved or your budget is used up. Nobody answers questions. Work with the tools you are given; you have no others.'''

TRACK = {
    'cold': 'The function is missing from {source}. A comment marks its place and names its signature. Write it from the disassembly.',
    'warm': 'The function is in {source}, marked "// @retail 0x{id}". It does the right thing or nearly so, but it does not compile to the retail '
            'bytes. Repair it, or write it anew.'}

TASK = '''# Task: match 0x{id}

Write C++ that the original compiler turns into exactly the bytes of one function of a game from 2004. The program around it is already
decompiled. {track}

- Function: 0x{id}, {size} bytes in retail. File: {source}
- Compiler: Visual C++ 7.1 (cl 13.10.3077). {ltcg}
- The function's definition must follow a line of its own: // @retail 0x{id}
- You may change any file under /work/src and /work/include, but no other function may stop matching.

## How to work
Your files are in /work. `asm` shows the retail code, `score` builds your version and measures it, `diff` shows both side by side. The game
file, the compiler and other tools are out of reach on purpose. A build takes 5 to 30 seconds. When a score is 0 you have a MATCH: call submit.

The score counts instructions that differ position by position. "aligned" and "operations" say more while you are far away: get the operations
right first, then the order, then the registers.

## What counts
Only a byte for byte match solves the task. If you do not get there, the best version you ever built counts as partial progress. Do not use
inline assembly, #pragma, volatile on globals, __declspec(noinline), dead stores, unused variables or tests that are always true
to steer the compiler: such a match is reported as not clean.

Budget: {builds} builds and {minutes} minutes, the compiler's own time not counted.{full}'''

FULL = '''

## More tools
/work/guides/RULES.md collects what is known about how this compiler decides. `backend` shows its decisions: which value gets which
register and why, and what the code would be if one decision fell the other way. Use that to find the cause; a forced decision cannot be part of
a solution.'''


EXPERT = FULL + '''

## Work like an expert
The starter kit below holds the retail listing with the fields it touches, everything the function calls, the helpers it was probably written with, the types and its closest
matched relatives: do not collect them again. The guide's chapter on a difference comes with the diagnosis when you need it (the whole guide is /work/guides/EXPERT.md; you need not read it).

1. Write the function from the kit in the manner of its relatives, with the program's own helpers, macros and field names wherever they fit, and score it. Keep the signature exactly as the task's comment gives it: its callers depend on it.
2. score also tells you what kinds of difference are left (diagnose), in the order to work on them. examples shows matched source for a place that you cannot explain.
3. Let a script write many variants and measure them with try_files. A build that gives code you have seen before is free.
4. After two or three builds that bring no more (aligned 60 or less), call search, with up to 20 ideas in the same message: rewrites of single places that mean the same. It tries
   their pairs and triples, and by itself thousands of versions with other shapes (one exit or many, nested or joined tests, a common end once or twice), a value read again or named,
   helpers in place of what they do, other widths and orders. Do not try such things one by one. Think about what it cannot do: what the code means, types, a wrong or missing
   operation, a helper it does not know. A better version goes into the workspace by itself, and you see what it changed: that shows what counts.
5. Before you submit, run check_all if you touched anything besides the function.

Your memory is short on purpose. When a session gets long, a line in [square brackets] at the end of a tool's answer asks you to write what you learned to /work/NOTES.md and to end
your turn. That line comes from this harness, not from a file: follow it at once. You go on with a fresh memory, your notes, the best version and what is known about it. Keep answers and commands short, and do not print whole files.'''


def task_text(r):
    ltcg = ('This file is compiled without link-time code generation.' if r.task['set'] == 'havok' else
            'The whole program is compiled with link-time code generation (/GL, /LTCG): the code of a function depends on its callers and callees, '
            'small functions are expanded in place, and internal functions may take arguments in registers.')
    return TASK.format(id=r.task['id'], size=r.task['size'], source=r.cut.source, track=TRACK[r.track].format(source=r.cut.source, id=r.task['id']),
                       ltcg=ltcg, builds=r.limits['builds'], minutes=r.limits['minutes'], full={'core': '', 'full': FULL, 'expert': EXPERT}[r.toolset])


def _tool(name, description, required=(), **properties):
    return dict(name=name, description=description, input_schema=dict(type='object', properties=properties, required=list(required)))


S, N = dict(type='string'), dict(type='integer')

CORE = [
    _tool('task', 'The task text again.'),
    _tool('asm', 'The retail disassembly of the task\'s function, with names for calls, globals and float constants; with an address, of another function.',
          address=dict(type='string', description='hexadecimal address of another function (optional)')),
    _tool('score', 'Builds the workspace as it is and measures the function. Shows compile errors. Costs one build.'),
    _tool('diff', 'The last build side by side with retail. ! marks rows that differ, ~ rows that differ only in registers or stack slots, '
          '? equal code that reads another global.',
          context=dict(type='integer', description='equal rows to show around a difference (3)'),
          start=dict(type='string', description='first retail offset, such as 0x120'), end=dict(type='string', description='retail offset to stop at')),
    _tool('try_files', 'Measures up to 60 whole versions of the task\'s source file in one call, for example written by a script to '
          '/work/variants/. Costs one build each. The workspace\'s own file stays as it is.', ['files'],
          files=dict(type='array', items=S, description='paths in /work')),
    _tool('read_file', 'Reads a file of the workspace with line numbers.', ['path'], path=S, start=N, lines=N),
    _tool('write_file', 'Writes a whole file.', ['path', 'text'], path=S, text=S),
    _tool('edit_file', 'Replaces a text that stands exactly once in a file.', ['path', 'old', 'new'], path=S, old=S, new=S),
    _tool('shell', 'Runs a bash command in /work, in a box without network: grep, sed, python3 and so on. The bench command there gives scripts the '
          'referee\'s tools (bench score, bench try FILE...).', ['command'], command=S,
          timeout=dict(type='integer', description='seconds, 120 if left out, at most 900')),
    _tool('submit', 'Ends the run. Your best version counts.'),
]
FULL_TOOLS = [
    _tool('backend', 'Looks into the compiler\'s back end for your current version. command: trace (register candidates, priorities and the order of '
          'decisions), webs (where each value lives, retail against yours), whatif (tries single forced decisions, 12 per call, and ranks them by the score; '
          'the next call goes on, and one can take minutes). Costs one build.', ['command'],
          command=dict(type='string', enum=['trace', 'webs', 'whatif']), file=S,
          options=dict(type='string', description='whatif: --kind prio,pick,cut,flag,height,ready,alias and --grep NAME narrow it down')),
]

EXPERT_TOOLS = [
    _tool('search', 'Tries thousands of versions of your best one by itself, without a word from you: other shapes, re-reads, helpers, widths, orders. Give it ideas too: 8 to 20 rewrites of single places that mean the same (a value named '
          'or not, a helper or its text, an index or a pointer, a loop kind, a test the other way round, a type). It tries each alone, then all pairs and triples, then small edits of its '
          'own on the best of them. This costs you one message instead of fifty. Its time and builds are free.',
          ideas=dict(type='array', description='rewrites inside the function', items=dict(type='object', required=['old', 'new'], properties=dict(
              old=dict(type='string', description='the text as it stands in the function, tabs included'), new=dict(type='string')))),
          minutes=dict(type='integer', description='6 if left out, at most 15')),
    _tool('examples', 'Matched functions that have the same instructions as retail at a place, with their source. Without arguments: for the first places that still differ. Free.',
          start=dict(type='string', description='retail offset, such as 0x120'), end=dict(type='string')),
    _tool('diagnose', 'Says what kinds of difference the last build still has (calls, operations, stack, registers, order), in the order to work on them, and '
          'which chapter of the guide belongs to each. Free.'),
    _tool('history', 'Every different code that your builds gave so far, best first. Free. Look here before you try a thing again.'),
    _tool('check_all', 'Builds the whole game with the workspace as it is and names the other functions that no longer match. Costs three builds. Do this '
          'before you submit a match that changed a header or another file.'),
]


MANY = _tool('try_files', 'Measures up to 240 whole versions of the task\'s source file in one call, for example written by a script to /work/variants/. Versions that differ only in '
             'the function and in inline helpers or macros before it are compiled together in half a minute and cost two builds in all; others cost one build each, one after the other. The workspace\'s own file stays as it is.', ['files'],
             files=dict(type='array', items=S, description='paths in /work'))


def tool_list(toolset):
    core = [MANY if t['name'] == 'try_files' else t for t in CORE] if toolset == 'expert' else CORE
    return core + (FULL_TOOLS if toolset != 'core' else []) + (EXPERT_TOOLS if toolset == 'expert' else [])
