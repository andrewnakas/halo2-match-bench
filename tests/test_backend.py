import types

import pytest

from h2mb import backend


@pytest.mark.parametrize('command, options, fine', [
    ('trace', '', True), ('whatif', '', True), ('whatif', '--kind prio,pick --grep _this', True), ('force', 'S 1 2 3', False), ('trace', '--sym x', False),
    ('whatif', '--bud 999', False), ('whatif', '--scratch other', False), ('whatif', '--kind', False), ('whatif', '--grep ../../etc', False),
    ('whatif', '--kind --budget=9', False)])
def test_only_harmless_options_reach_the_tool(command, options, fine):
    ref = types.SimpleNamespace(cfg=types.SimpleNamespace(tools={}))
    assert ('not set up' in backend.run(ref, command, 'a.cpp', options)) is fine
