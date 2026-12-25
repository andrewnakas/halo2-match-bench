import pytest

from h2mb import listing

pytest.importorskip('capstone')


def rows(code, names, va=0x1000):
    return listing.rows(bytes.fromhex(code), va, lambda v: names.get(v, ('g_%x' % v, False)), lambda v, o: v >= 0x400000)


def test_names_of_data_do_not_count_but_callees_do():
    load = 'a1 00 00 40 00 c3'                                  # mov eax, [0x400000]; ret
    a, b = rows(load, {0x400000: ('string_abc', False)}), rows(load, {})
    assert 'string_abc' in a[0].text and 'g_400000' in b[0].text and listing.measure(a, b) == (0, 0)
    call = 'e8 fb ff 3f 00 c3'                                  # call 0x401000; ret
    a, b = rows(call, {0x401000: ('function_1', True)}), rows(call, {0x401000: ('function_2', True)})
    assert listing.measure(a, b)[0] == 1


def test_registers_count_for_aligned_only():
    a, b = rows('8b c1 c3', {}), rows('8b c2 c3', {})             # mov eax, ecx / mov eax, edx
    assert listing.measure(a, b) == (1, 0) and '~' in listing.side_by_side(a, b)


def test_another_global_is_shown():
    a, b = rows('a1 00 00 40 00 c3', {}), rows('a1 04 00 40 00 c3', {})
    assert listing.measure(a, b) == (0, 0) and listing.side_by_side(a, b).split('\n')[1].startswith('?')


def test_a_jump_is_compared_by_what_it_is():
    a, b = rows('74 01 90 c3', {}), rows('74 00 c3', {})
    assert listing.measure(a, b)[0] == 1


def test_jump_tables_are_data():
    # jmp [eax*4 + 0x1008]; ret; the table: two entries, then a byte
    a = rows('ff 24 85 08 10 00 00 c3 07 10 00 00 00 10 00 00 01', {})
    assert [r.text for r in a][1:] == ['ret', 'dd +0x7', 'dd +0x0', 'db 0x1']
    b = rows('90 ff 24 85 09 10 00 00 c3 08 10 00 00 01 10 00 00 01', {})
    assert listing.measure(a, b)[0] == 1                              # only the nop: the entries moved with the code


def test_a_number_that_looks_like_an_address():
    code = bytes.fromhex('c7 05 00 00 40 00 00 50 41 00 8d b0 40 50 41 00 c3')   # mov [0x400000], 0x415000; lea esi, [eax + 0x415040]; ret
    name = lambda v: ('g_%x' % v, False)
    ours = listing.rows(code, 0x1000, name, listing.fields(code, {2, 3, 4, 5}))
    assert 'g_400000' in ours[0].text and '0x415000' in ours[0].text and '0x415040' in ours[1].text
    assert listing.numbers(ours) == {0x415000, 0x415040}
    guess = lambda v, _: v >= 0x400000
    assert listing.measure(ours, listing.rows(code, 0x1000, name, guess))[0] == 2
    assert listing.measure(ours, listing.rows(code, 0x1000, name, lambda v, o: guess(v, o) and v not in listing.numbers(ours))) == (0, 0)


def test_a_string_shows_as_itself():
    from h2mb import judge
    memory = {1: b'zlib pool\0' + bytes(60), 2: b'ab\0' + bytes(60), 3: bytes([1, 2, 3, 4, 5, 0]) + bytes(60)}
    retail = type('R', (), dict(read=lambda self, va, n: memory[va][:n]))()
    assert judge.string_note(retail, 1) == '    ; "zlib pool"' and not judge.string_note(retail, 2) and not judge.string_note(retail, 3) and not judge.string_note(retail, 9)
