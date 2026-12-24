from h2mb import rules


def test_includes_stay_inside():
    for bad in ('#include "/home/x/src/a.cpp"', '#include "Z:/x.cpp"', '#include "../../a.cpp"', '#include <../a.h>', '#include "\\\\home\\\\x"', '#define F "a"\n#include F',
                '#inc\\\nlude "/etc/x"', '# include /**/ "/etc/x"', '#import "z:/a.tlb"'):
        assert rules.forbidden(bad), bad
    assert not rules.forbidden('#include "globals.h"\n#include <xtl.h>\n#include "a/b.h"')


def test_raw_code():
    for bad in ('__asm nop', '__asm { _emit 0x90 }', '__declspec(naked) void f();', '#pragma code_seg(".x")', '__as\\\nm nop'):
        assert rules.forbidden(bad), bad
    assert not rules.forbidden('long a; __asm fistp a', 'long a; __asm fistp a')
    assert not rules.forbidden('// __asm in a comment')


def test_steering():
    assert rules.steering('#pragma inline_depth(0)') == ['#pragma'] and not rules.steering('#pragma pack(push, 1)')
    assert rules.steering('__declspec(noinline) f()') and not rules.steering('__assume(0)')
