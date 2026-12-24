import re

import pytest

from h2mb import carve

SOURCE = '''// @flags /O2 /Gr
/* a file */
#include "globals.h"

struct s_old { long a; };

/* only the target reads this: found late */
struct s_secret
{
	long unknown0;
};
typedef char assert_secret[(sizeof(s_secret) == 4) ? 1 : -1];

extern long g_123456; /* shared */

static inline long keep_me(long x) { return x + 1; }

/* names for the numbering */
static inline long scale_named(long x)
{
	long y = x * 2; /* ) } */
	return y;
}

// @retail 0x1000
long function_1000(long x) { return keep_me(x); }

// score 5 (was 9): tried a lot
// more notes
// @retail 0x2000 standard
bool __stdcall function_2000(s_secret *s, char const *t)
{
	char c = '}';
	return scale_named(s->unknown0) + keep_me(g_123456) > 0 && t[0] != c;
}

// @retail 0x3000
void c_thing::run(void)
{
	function_1000(g_123456);
}
'''


def test_chunks_find_markers():
    marks = {c.marker: c.names for c in carve.chunks(SOURCE) if c.marker}
    assert marks == {0x1000: ['function_1000'], 0x2000: ['function_2000'], 0x3000: ['run']}


def test_carve_removes_target_notes_and_orphans():
    c = carve.carve(SOURCE, 0x2000)
    for word in ('score 5', 'more notes', 'scale_named', 's_secret\n', 'found late', 'standard', "'}'", 'assert_secret'):
        assert word not in c.text, word
    for word in ('// @flags /O2 /Gr', 'keep_me', 'function_1000(long x)', 's_old', 'g_123456', 'TASK 0x2000'):
        assert word in c.text, word
    assert 'struct s_secret;\nbool __stdcall function_2000(s_secret *s, char const *t);' in c.text
    assert c.target.startswith('bool __stdcall function_2000')


def test_what_was_known_before_stays():
    c = carve.carve(SOURCE, 0x2000, before='static inline long scale_named(long x)\n{\n long y = x*2;\n return y;\n}\n')
    assert 'scale_named' in c.text and 's_secret\n' not in c.text


def test_member_function_has_no_loose_declaration():
    c = carve.carve(SOURCE, 0x3000)
    assert 'void c_thing::run(void) */' in c.text and 'run(void);' not in c.text


def test_without_notes_keeps_lines():
    s = carve.without_notes(SOURCE.replace("char c = '}';", "char c = '}'; // tried 5 ways"), 0x2000)
    assert s.count('\n') == SOURCE.count('\n') and 'score 5' not in s and 'tried' not in s and "'}'" in s
    assert '// @retail 0x2000 standard' in s and 'names for the numbering' in s


def test_scrub_keeps_lines_and_code():
    t = 'int a; // see 0x206090\n/* 0x206090:\n long story */ int b; // 0x1234\ncall(0x206090);\n'
    s = carve.scrub(t, 0x206090)
    assert s.count('\n') == t.count('\n') and 'story' not in s and '0x1234' in s and 'call(0x206090)' in s


def test_solution_round_trip():
    c = carve.carve(SOURCE, 0x2000)
    s = c.solution()
    assert carve._norm(s).count('scale_named') == 2 and '// @retail 0x2000 standard\nbool' in s and 'TASK' not in s
    assert s.count('function_2000(') == 1
    assert sorted(x.names for x in carve.chunks(s) if x.marker) == [['function_1000'], ['function_2000'], ['run']]


def test_member_solution_round_trip():
    s = carve.carve(SOURCE, 0x3000).solution()
    assert s.count('c_thing::run(void)') == 1 and s.count('function_1000(') == 2


def test_both_branches_of_a_conditional():
    text = '// @retail 0x10\nvoid f(int a)\n{\n#if X\n\tif (a) {\n#else\n\tif (!a) {\n#endif\n\t}\n}\nint after;\n'
    c = carve.chunks(text)
    assert [x.kind for x in c] == ['comment', 'function', 'declaration'] and c[1].text.endswith('}\n}')


NOTES = '''/* the file: function_2000 and others */
// @retail 0x1000
long function_1000(void) { return 1; }

// F575 lead (held): a second byte match for 0x2000 reads the key into a local
// ahead of the count update.

// AC708: the walk as a cursor.

/* unchanged at 65 */
struct s_keys { long count; };      // two longs
extern long g_1;
// retail loads it twice

// @retail 0x2000
long function_2000(void) { return 2; }

// 0x3000: tried 5 ways
// @retail 0x3000
long function_3000(void) { return function_2000(); /* see 0x2000 */ }
'''


@pytest.mark.parametrize('text', [NOTES, NOTES.replace('// @retail 0x2000\nlong function_2000(void) { return 2; }', '/* TASK 0x2000: write this function here. */\nlong function_2000(void);')])
def test_no_note_about_the_function_survives(text):
    s = carve.scrub(text, 0x2000)
    for gone in ('F575', 'ahead of', 'AC708', 'cursor', 'unchanged', 'loads it twice', 'see 0x2000'):
        assert gone not in s
    for kept in ('the file: function_2000 and others', 'two longs', 'tried 5 ways', '@retail 0x3000', 'long function_2000(void)', '{ long count; };'):
        assert kept in s
    assert s.count('\n') == text.count('\n') and ('@retail 0x2000' in s or '/* TASK 0x2000: write' in s)
