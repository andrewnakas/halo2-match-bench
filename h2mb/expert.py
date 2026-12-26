"""The expert toolset: everything that helped to finish the real project, as a few tools with a guide each (guides/EXPERT.md).

- the same source is never built twice, and a build that gives code already seen is handed back (54 % of all builds of the first campaign did)
- history: what was tried, by the code it gave
- diagnose: names the kinds of difference that are left, and the next step for each
- check_all: a build of the whole game, to see which other functions a version breaks"""
import collections
import hashlib
import os
import re
import shutil
import time
from difflib import SequenceMatcher

from . import carve, helpers, kit, listing, workspace
from .referee import Over, Referee, unpack

REBATE = 4                     # so many builds in all, for each one of the budget
SESSION = 190_000              # characters that a model has been shown when its session should end (about 65,000 tokens)
GRACE = 25_000                 # and so many more until the tools refuse
ODD = 12                       # so many files that need a build of their own are built from one large batch
NEAR = 60                      # rows: from here on the search without a model is worth its time


def plain(text):
    """A source without what cannot change the code: comments and spaces. Lines stay (__LINE__), and so do literals and markers (// @...)."""
    out, i = [], 0
    while i < len(text):
        j = carve.skip_literal(text, i)
        if j == i:
            out.append(text[i])
            i += 1
            continue
        piece = text[i:j]
        out.append(piece if piece[0] != '/' or re.match(r'//\s*@', piece) else ' ' + '\n' * piece.count('\n'))
        i = j
    text, out, i = ''.join(out), [], 0
    for m in re.finditer(r'[ \t]+', text):
        out += [text[i:m.start()], (m.start(), m[0])]
        i = m.end()
    out.append(text[i:])
    inside = literal_spans(text)
    return ''.join(x if isinstance(x, str) else x[1] if x[0] in inside else ' ' for x in out).replace(' \n', '\n').replace('\n ', '\n')


def literal_spans(text):
    """The positions inside string and character literals."""
    out, i = set(), 0
    while i < len(text):
        j = carve.skip_literal(text, i)
        if j != i and text[i] != '/':
            out.update(range(i, j))
        i = max(j, i + 1)
    return out


def code_of(r):
    rows = ['%s %s' % (x[0], x[1]) for x in r['ours']]
    return hashlib.sha1('\n'.join([str((r['lock'], r['dist'], r['size'])), *rows]).encode('latin1', 'replace')).hexdigest()[:12]


class Expert(Referee):
    def __init__(self, cfg, task, track, out, toolset='expert', limits=None):
        super().__init__(cfg, task, track, out, 'expert', limits)
        self.by_source, self.by_code, self.real = {}, collections.OrderedDict(), 0
        self.same = ''
        self.shown, self.session, self.searched, self.found, self.kit_text = 0, 1, collections.Counter(), '', None
        self.finishing, self.waited_for = False, 0                 # results of a search that began in time still count; how often submit went on searching
        self.read = set()                                              # chapters of the guide shown in this session
        self.confirmed, self.sound, self.held = {}, None, 0         # what a match breaks, by its files; the last match that breaks nothing
        workspace.write(os.path.join(self.work, 'NOTES.md'), '')

    # -- sessions: short memories, good notes ------------------------------------------------------------------------------------

    def call(self, tool, args=None):
        over = self.shown > SESSION + GRACE
        if over and tool not in ('submit', 'budget') and 'NOTES' not in str(args):
            self.calls += 1
            return False, 'This session is over. Write what you learned to /work/NOTES.md and end your turn: you go on at once with a fresh memory, the notes and the best version.'
        ok, text = super().call(tool, args)
        self.shown += len(text) + len(str(args or ''))
        if self.shown > SESSION and tool not in ('submit', 'budget') and not self.done:
            text += '\n\n[Your memory for this session is nearly full. Write what you learned (what helped, what did nothing, what to try next) to /work/NOTES.md, make sure ' \
                    'that your best version is in place, and end your turn. You go on at once with a fresh memory.]'
        return ok, text

    def begin(self):
        """Before the first model: the version that was given is measured, and searched from if it is near. True if that solved the task."""
        path = os.path.join(self.work, self.cut.source)
        if not os.path.exists(path) or '(it is not' in self._function(workspace.read(path)):
            return False
        with self.lock:
            self._allowed()
            self.tree.apply(self.work, self.base)
            self.tree.put(self.cut.source, workspace.read(path))      # the tree has the file with the old notes about the function: they would come back with the best version
            r = self._judge()
            self._note(r, self.tree.touched | {self.cut.source}, 'as given')
            self.last = r
            self.builds = 0                                       # it costs the model nothing
            self._search_if_near()
            if self.best and self.best[1]['match']:
                self._confirm()
                if self.sound:
                    self.event('solved without a model')
                    self.done = True
            return self.done

    def opening(self):
        """The first message of a session: the task, and the kit or what is known by now."""
        from . import prompts
        self.read = set()
        text = prompts.task_text(self)
        if self.kit_text is None:
            self.kit_text = self._kit()
        body = '\n\n' + self.kit_text if self.session == 1 else self.card()
        if self.session == 1 and self.last and self.last['ok']:
            body += '\n## The version in the workspace, measured\n%s\n\n%s\n\n%s\n' % (Referee.say(self, self.last), self.t_diagnose(), self.t_diff())
            if self.found:
                body += '\n## The search has already worked on it\n' + self.found + '\n'
        self.shown = len(text) + len(body)
        self.event('session', n=self.session, chars=self.shown)
        return text + body

    def _kit(self):
        from . import examples, kit
        try:
            self.idx = examples.index(self.cfg, self.reference)
            rows = examples.Retail(self.cfg).rows(self.va, self.task['size'])
            return kit.build(self, self.t_asm(), rows, self.idx)
        except Exception as e:                                # a machine without the game file at hand, or a test
            self.idx = None
            self.event('kit', error=repr(e)[:200])
            return '# Retail\n' + self.t_asm()

    def between(self):
        """Called when the model has stopped. Runs the search if it is worth it. Returns the opening of the next session, or None to go on in the same one."""
        if self.done:
            return None
        searched = self._search_if_near()
        if not searched and self.shown <= SESSION:
            return None
        self.session += 1
        return self.opening()

    def card(self):
        """Where the work stands, for a model that remembers nothing."""
        out = ['# You are in session %d. This is what your earlier sessions left' % self.session]
        notes = workspace.read(os.path.join(self.work, 'NOTES.md')).strip()
        out.append('## Your notes\n' + (notes[-6000:] or '(none)'))
        if self.found:
            out.append('## The search without a model\n' + self.found)
        if self.best:
            _, r, files = self.best
            for rel, t in files.items():                      # the workspace goes back to the best version
                if t is not None:
                    workspace.write(os.path.join(self.work, rel), t)
            self.last = r
            out.append('## The best version, now in the workspace: score %d, aligned %d, operations %d\n```cpp\n%s\n```' % (
                r['lock'], r['dist'], r['sem'], self._function(files.get(self.cut.source) or '')))
            out.append('## What is left\n' + self.t_diagnose())
            out.append('## The rows\n' + self.t_diff())
            m = re.search(r'^## Retail\n(.*?)(?=^## |\Z)', self.kit_text or '', re.M | re.S)
            if m and len(m[1]) < 16000:                       # the first thing that every session asked for
                out.append('## Retail\n' + m[1].strip())
            out.append('## Tried so far\n' + '\n'.join(self.t_history().split('\n')[:14]))
        out.append('The starter kit (retail listing, callees, types, relatives) is in /work/KIT.md: read the parts you need.')
        workspace.write(os.path.join(self.work, 'KIT.md'), self.kit_text or '')
        return '\n\n' + '\n\n'.join(out)

    def _function(self, text):
        m = re.search(r'^//\s*@retail 0x0*%x\b' % self.va, text, re.M | re.I)
        if not m:
            return '(it is not in the file)'
        try:
            return text[m.start():carve.match(text, text.index('{', m.end())) + 1]
        except ValueError:
            return text[m.start():m.start() + 6000]

    def check(self):
        if not self.finishing:
            super().check()

    def left(self):
        """Minutes until the end of the whole run, by its --wall."""
        return self.limits['wall'] - (time.time() - self.began) / 60 if self.limits.get('wall') else 1e6

    # -- the search without a model -----------------------------------------------------------------------------------------------

    def _search_if_near(self):
        from . import search
        if not self.best or self.best[1]['match'] or not self.best[1].get('dist') or self.best[1]['dist'] > NEAR or self.searched[code_of(self.best[1])] > 1 or self.left() < 3 or not search.available(self.cfg, self.task):
            return False
        self.found = self._search(8)
        return True

    def _search(self, minutes, ideas=()):
        from . import search
        _, r, files = self.best
        self.searched[code_of(r)] += 1
        minutes = max(1, min(minutes, self.left() - 1.5))
        for rel, t in files.items():
            if t is not None:
                workspace.write(os.path.join(self.work, rel), t)
        self.tree.apply(self.work, self.base)
        with self.clock_stopped():
            paths, said = search.run(self, os.path.join(self.work, self.cut.source), minutes, ideas=ideas)
        before, builds = r['dist'], self.builds
        self.finishing = True
        try:
            table = Referee.t_try_files(self, [p[len(self.work) + 1:] for p in paths]) if paths else ''
        finally:
            self.finishing = False
        self.builds = builds                                  # its versions cost the model nothing
        after = self.best[1]
        self.event('search', said=said, before=before, after=after['dist'], match=after['match'])
        changed = ''
        if after['match'] or after['dist'] < before:              # the better version goes into the workspace, and the model sees what is new in it
            import difflib
            old, new = self._function(files.get(self.cut.source) or ''), self._function(self.best[2].get(self.cut.source) or '')
            for rel, t in self.best[2].items():
                if t is not None:
                    workspace.write(os.path.join(self.work, rel), t)
            self.last = after
            lines = [l for l in difflib.unified_diff(old.split('\n'), new.split('\n'), n=0, lineterm='') if not l.startswith(('---', '+++', '@@'))]
            changed = '\nWhat it changed (this version is in the workspace now):\n' + '\n'.join(lines[:60]) if not after['match'] else ''
        return 'From the best version (aligned %d) it tried %s. %s\n%s' % (
            before, said, 'It found a MATCH, which is now in the workspace.' + self._confirm() if after['match'] else 'Better: aligned %d.' % after['dist']
            if after['dist'] < before else 'Nothing better: small edits of this version are used up. Another reading of the source is needed.',
            '\n'.join(table.split('\n')[:len(paths)])) + changed

    def t_search(self, minutes=6, ideas=()):
        """Thousands of small edits of the best version, tried without you. ideas: rewrites of yours, whose combinations come first."""
        from . import search
        if not search.available(self.cfg, self.task):
            return 'The search is not set up on this machine.'
        if not self.best:
            return 'Nothing that builds yet: call score first.'
        body, good, bad = self._function(self.best[2].get(self.cut.source) or ''), [], []
        for i in list(ideas or [])[:40]:
            old, new = (i.get('old'), i.get('new')) if isinstance(i, dict) else (i[0], i[1])
            (good if old and new is not None and old in body and old != new else bad).append((str(old), str(new)))
        if ideas and not good:
            return 'None of the old texts stands in the function as the best version has it. Copy them from there, with their tabs.'
        if not good and self.searched[code_of(self.best[1])] > 1:
            return ('It has already searched twice round the best version by itself. Give it ideas: 8 to 20 rewrites that mean the same (old, new), and it tries their combinations; '
                    'or bring it a better or another form.')
        far = self.best[1]['dist'] > 100                      # small edits are not what such a version lacks
        self.found = self._search(3 if far else max(1, min(15, int(minutes))), good)
        return self.found + ('\nThis version is still far off: read what retail does and what is missing, before you search again.' if far else '') + ('\nNot used, because the old text is not in the function: ' + '; '.join(repr(o[:50]) for o, _ in bad[:5]) if bad else '')

    def _asm_spec(self):
        import json
        spec = json.load(open(super()._asm_spec()))
        path = os.path.join(self.tree.root, 'build', 'h2mb-asm-spec.json')
        json.dump(dict(spec, plain_numbers=True), open(path, 'w'))
        return path

    # -- examples ----------------------------------------------------------------------------------------------------------------

    def t_examples(self, start=None, end=None):
        """Matched functions with the same instructions as retail has at a place."""
        from . import examples
        if self.kit_text is None:
            self.kit_text = self._kit()
        if not getattr(self, 'idx', None):
            return 'No examples on this machine.'
        retail = unpack(self.last['retail']) if self.last and self.last['ok'] else None
        masked = examples.Retail(self.cfg).rows(self.va, self.task['size'])
        if start is not None:
            lo, hi = int(str(start), 0), int(str(end), 0) if end is not None else int(str(start), 0) + 40
            places = [[x.loose for x in masked if lo <= x.offset < hi]]
        elif retail:
            places = [[x.loose for x in masked if a <= x.offset < b] for a, b in regions(unpack(self.last['ours']), retail)[:3]]
        else:
            return 'Give a start and an end (offsets in retail), or build something first.'
        out, had = [], {self.va}
        for rows in places:
            length, hits = examples.at_place(self.idx, rows, had, 2)
            if not hits:
                out.append('No matched function has %s in one piece.' % ' ; '.join(rows[:4]))
            for va, k in hits:
                t = examples.source_of(self.work, self.idx, va, 45)
                if t:
                    had.add(va)
                    out.append('0x%x has %d of these rows in one piece (from its row %d): %s' % (va, length, k, t))
        return '\n\n'.join(out)

    def t_asm(self, address=None):
        """The task's own listing with the names of the fields, as in the kit."""
        text = super().t_asm(address) if address else super().t_asm()
        own = not address or int(str(address), 16) == self.va
        return kit.annotated(text, self.notes) if own and getattr(self, 'notes', None) else text

    def _named(self, text):
        """The rows of a diff that differ, with the names of the fields that retail touches there."""
        out = []
        for l in text.split('\n'):
            m = re.match(r'[!~?] \+([0-9a-f]+)\s', l)
            note = getattr(self, 'notes', {}).get(int(m[1], 16)) if m else None
            out.append('%s  ; %s' % (l.rstrip(), note) if note else l)
        return '\n'.join(out)

    def t_diff(self, context=1, start=None, end=None):
        return self._named(self._diff(context, start, end))

    def _diff(self, context=1, start=None, end=None):
        """Only the first places that differ: the whole listing is what costs most."""
        r = self.last
        if start is None and end is None and r and r['ok'] and not r['match']:
            places = regions(unpack(r['ours']), unpack(r['retail']))
            if len(places) > 4:
                text = super().t_diff(context, places[0][0], places[3][1])
                return text[:9000] + '\n... %d more places: %s. Give start and end to see one.' % (
                    len(places) - 4, ', '.join('+%#x..+%#x' % p for p in places[4:16]))
        return super().t_diff(context, start, end)[:14000]

    # -- builds that bring nothing are free ------------------------------------------------------------------------------------

    def _judge(self):
        h = hashlib.sha1()
        for rel in sorted({*self.tree.touched, self.cut.source}):
            p = os.path.join(self.tree.root, rel)
            h.update(('%s\0%s\0' % (rel, plain(workspace.read(p)) if os.path.exists(p) else '')).encode('latin1', 'replace'))
        key = h.hexdigest()
        self.same = ''
        if key in self.by_source:
            r, n = self.by_source[key]
            self.same = 'the same source as build %d but for comments and spacing: not built again' % n
            self.event('spared', n=n)
            return r
        if self.real >= REBATE * self.limits['builds']:
            raise Over('No builds left. Your best version counts.')
        self.real += 1
        r = super()._judge()
        self.by_source[key] = r, self.real
        if r['ok']:
            self.last_error = None
            code = code_of(r)
            if code in self.by_code:
                self.builds -= 1
                self.same = 'the same code as build %d: this build is free' % self.by_code[code]['n']
                self.by_code[code]['times'] += 1
                self.event('refunded', n=self.by_code[code]['n'])
            else:
                self.by_code[code] = dict(n=self.real, r=r, times=1, label='')
        return r

    def _note(self, r, changed, label=''):
        super()._note(r, changed, label)
        if r['ok']:
            seen = self.by_code.get(code_of(r))
            if seen and not seen['label']:
                seen['label'] = label or 'the workspace'

    def say(self, r):
        if not r['ok']:
            from . import fields, kit
            try:                                                        # the files as they are now: the model may have added types
                src = kit.Source(self.work)
                hints = kit.hints(src, r['errors'], self.cut.source, fields.layouts_of(src, self.cut.source))
            except Exception as e:
                hints, _ = [], self.event('hints', error=repr(e)[:200])
            return super().say(r) + ('\n\nAbout these names:\n' + '\n'.join('  ' + h for h in hints) if hints else '')
        return super().say(r) + ('\n(%s)' % self.same if self.same else '')

    def t_try_files(self, files):
        files = list(files)[:240]
        quick = self._quick(files) if len(files) >= 4 else None
        text = quick or super().t_try_files(files)
        return text + '\n%d different codes so far; history lists them' % len(self.by_code) + self._confirm()

    def _quick(self, files):
        """All versions in one link, and only the two best through the judge. None: do it the slow way."""
        from . import search
        self._allowed()
        self.tree.apply(self.work, self.base)
        source = os.path.join(self.work, self.cut.source)
        here = workspace.read(source) if os.path.exists(source) else ''
        if search.outside(here, self.va) is None and os.path.isfile(self.path(files[0])):       # the workspace has no version yet: they are versions of the first one
            here = workspace.read(self.path(files[0]))
        game = self.task['set'] == 'game'
        here = search.tidy(here, self.va) if game else here
        own = search.outside(here, self.va)
        paths, table, texts, rest = {}, [], {}, []
        if not own:
            return None
        for f in files:
            p = self.path(f)
            t = workspace.read(p) if os.path.isfile(p) else ''
            if not t or self.reasons({self.cut.source: t}):                # the slow way says why
                rest.append(f)
                continue
            paths[p] = f
            texts[p] = search.tidy(t, self.va) if game else t
        start, moved = None, {p: p for p in paths}
        if len(paths) < 4:
            return None
        if game:
            odd = [p for p, t in texts.items() if search.outside(t, self.va) != own and not search.together(here, [t], self.va)]     # they differ in more: one by one
            if len(texts) - len(odd) < 4:
                return None
            for p in odd:
                del texts[p], moved[p]
                rest.append(paths.pop(p))
            same = [here, *texts.values()]
            if any(search.outside(t, self.va) != own for t in same):                    # they bring helpers of their own along
                same = search.together(here, same, self.va)
                if not same:
                    return None
            folder = os.path.join(self.tree.root, 'build', 'h2mb-together')
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder)
            start = os.path.join(folder, 'start.cpp')
            workspace.write(start, same[0])
            for k, (p, t) in enumerate(zip(texts, same[1:])):
                moved[p] = os.path.join(folder, '%03d.cpp' % k)
                workspace.write(moved[p], t)
        self.tree.put(self.cut.source, here)
        def measure(part, tries=3):
            """One link for all; if that fails, one for each half: whatever cannot be compiled spoils only what is with it."""
            got = search.batch(self, [moved[p] for p in part], start)
            if got:
                return {p: got[moved[p]] for p in part}
            self.event('batch', files=len(part), failed=True)
            half = len(part) // 2
            return {**measure(part[:half], tries - 1), **measure(part[half:], tries - 1)} if tries and half >= 2 else {}
        with self.clock_stopped():
            r = measure(list(moved))
        if not r and len(paths) <= ODD:
            return None
        rest += [paths.pop(p) for p in list(paths) if p not in r]
        self.event('batch', files=len(files), codes=len({x.get('code') for x in r.values()}), errors=sum(bool(x.get('error')) for x in r.values()))
        first, good = {}, []
        for p, x in sorted(r.items(), key=lambda q: (q[1].get('d') is None, q[1].get('d'))):
            if x.get('error'):
                continue
            if x['code'] not in first:
                first[x['code']] = paths[p]
                good.append(paths[p])
                table.append('%-32s aligned about %s' % (paths[p], x['d']))
            else:
                table.append('%-32s same code as %s' % (paths[p], first[x['code']]))
        errors = collections.Counter(re.sub(r'^\s*\(\d+\)\s*:\s*', '', x['error']) for x in r.values() if x.get('error'))
        failed = [paths[p] for p, x in r.items() if x.get('error')]
        head = '%d files in one link: %d different codes%s. The best ones, measured exactly:\n' % (len(paths), len(first), ', %d do not compile' % len(failed) if failed else '')
        exact = super().t_try_files(good[:2]) if good else ''
        return head + exact + ('\nAll:\n' + '\n'.join(table[:30]) + ('\n... %d more' % (len(table) - 30) if len(table) > 30 else '')) + (
            '\nDo not compile: %s\n' % ', '.join(failed[:12]) + '\n'.join('  %dx %s' % (n, e) for e, n in errors.most_common(3)) if failed else '') + (
            '\n\nThese cannot go with the others (they differ outside the function in more than helpers, do not compile, or are not allowed) and were built one by one:\n' + super().t_try_files(rest[:ODD]) +
            ('\nNot measured: %d more of that kind' % (len(rest) - ODD) if len(rest) > ODD else '') if rest else '')

    def _pointless(self, errors):
        line = re.sub(r'\(\d+\)|\d+', '', (errors or ['?'])[0])
        again, self.last_error = line == getattr(self, 'last_error', None), line
        return again

    def t_history(self):
        """Every different code so far, best first."""
        rows = sorted(self.by_code.values(), key=lambda x: (not x['r']['match'], x['r']['dist'], x['r']['lock']))
        out = ['build  aligned  score  operations  size  times  first seen in']
        out += ['%5d  %7d  %5d  %10d  %4d  %5d  %s' % (x['n'], x['r']['dist'], x['r']['lock'], x['r']['sem'], x['r']['size'], x['times'], x['label'])
                for x in rows[:40]]
        return '\n'.join(out) + '\n' + self.budget()

    # -- a match is only one if the rest of the game still matches ---------------------------------------------------------------

    def t_score(self):
        text, r = super().t_score(), self.last
        if r and r['ok'] and not r['match'] and not self.same:
            text += '\n\n' + self.t_diagnose()[:5000] + self._missing_helpers()
        return text + self._confirm()

    def _missing_helpers(self):
        """The helpers that retail probably holds and the version does not name, where the rows still differ."""
        path = os.path.join(self.work, self.cut.source)
        body = self._function(workspace.read(path)) if os.path.exists(path) else ''
        places = regions(unpack(self.last['ours']), unpack(self.last['retail']))
        told = [h for h in getattr(self, 'likely', []) if h['weight'] >= 16 and not re.search(r'\b%s\b' % h['name'], body) and
                any(a <= h['end'] and h['start'] <= b for a, b in places)][:3]
        if not told:
            return ''
        return '\n\nHelpers of the program that retail probably holds there and your version does not use:\n' + '\n'.join(
            '   +%#x..+%#x %s (%s, %d matched functions use it)' % (h['start'], h['end'], h['name'], helpers.odds(h['weight']), h['users']) for h in told)

    def _confirm(self):
        """The whole game is built for every new match, off the clock: a model should hear what it broke while it can still repair it."""
        if not self.best or not self.best[1]['match']:
            return ''
        files = self.best[2]
        key = hashlib.sha1(repr(sorted((k, plain(v) if v else '') for k, v in files.items())).encode('latin1', 'replace')).hexdigest()
        if key not in self.confirmed:
            from . import verdict
            kept = {rel: workspace.read(p) for rel, p in ((rel, os.path.join(self.tree.root, rel)) for rel in {*self.tree.touched, *files}) if os.path.exists(p)}
            for rel, t in files.items():
                if t is not None:
                    self.tree.put(rel, t)
            with self.clock_stopped():
                game, error = verdict.whole_game(self, self.tree.root)
            for rel, t in kept.items():
                self.tree.put(rel, t)
            self.confirmed[key] = ['the build of the whole game failed: ' + str(error)[-300:]] if error or not game else game['lost'] + ([] if game['target'] else ['the function itself'])
            self.event('confirm', lost=self.confirmed[key][:20])
        lost = self.confirmed[key]
        if not lost:
            self.sound = self.best
            return '\n[checked: the whole game was built, and no other function is lost. Call submit.]'
        if self.sound:
            self.best = self.sound
            return '\n[this match breaks other functions (%s); an earlier one breaks none and is kept: call submit]' % _names(lost)
        return ('\n[checked: NOT SOLVED YET. In the whole game this version breaks functions that matched before: %s. Look at what it changed besides the body: the signature must '
                'stay as the program declares it, without a calling convention or parameter types of your own; a header, a helper or a flag line that others use must stay as it was. '
                'Repair that and score again.]' % _names(lost))

    def verdict(self, full=True):
        from . import search
        search.forget(self)
        return super().verdict(full)

    def t_submit(self):
        if self.best and self.best[1]['match'] and not self.sound and self.held < 2 and self.builds < self.limits['builds'] and self.minutes() < self.limits['minutes']:
            self.held += 1
            said = self._confirm()
            if not self.sound:
                return 'Not submitted.' + said
        if self.best and not self.best[1]['match'] and self.waited_for < 3 and self.minutes() < self.limits['minutes']:
            before = self.best[1]['dist']                         # time is left, and a search costs the model nothing
            if self._search_if_near():
                self.waited_for += 1
                if not self.best[1]['match'] and self.best[1]['dist'] < before:
                    return 'Not submitted yet, there is time left. ' + self.found
        return super().t_submit()

    # -- what is left, and what to do about it -----------------------------------------------------------------------------------

    def t_diagnose(self):
        r = self.last
        if not r or not r['ok']:
            return 'Nothing built yet: call score first.'
        text, chapters = diagnosis(unpack(r['ours']), unpack(r['retail']), r, getattr(self, 'notes', {}))
        if chapters and chapters[0] not in self.read:                 # each chapter once per session, when it is needed
            self.read.add(chapters[0])
            text += '\n\nThe guide on this:\n' + chapter(chapters[0])
        return text

    def t_check_all(self):
        """Builds the whole game with the workspace as it is. Costs three builds."""
        from . import verdict
        if self.builds + 3 > self.limits['builds']:
            raise Over('Not enough builds left: check_all costs three.')
        self._allowed()
        self.builds += 3
        self.tree.apply(self.work, self.base)
        with self.clock_stopped():
            game, error = verdict.whole_game(self, self.tree.root)
        if error or not game:
            return 'The whole game does not build:\n' + str(error)[-1500:]
        self.event('check_all', target=game['target'], lost=game['lost'])
        lost = ', '.join('0x' + v.lstrip('0') for v in game['lost'][:20])
        return ('The function %s in the whole game.\n' % ('matches' if game['target'] else 'does NOT match') +
                ('No other function is lost.' if not lost else 'LOST, they matched before: %s. Such a version does not count as solved.' % lost) + '\n' + self.budget())


def regions(ours, retail, gap=6):
    """The places of retail that differ, as offsets with a little around them; places close together are one."""
    m = SequenceMatcher(None, [r.exact for r in ours], [r.exact for r in retail], autojunk=False)
    out = []
    for tag, _, _, j1, j2 in m.get_opcodes():
        if tag == 'equal':
            continue
        a, b = max(0, j1 - 2), min(len(retail) - 1, j2 + 2)
        if out and a - out[-1][1] <= gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(retail[a].offset, retail[b].offset + 1) for a, b in out]


REG = listing.REGISTERS
MEMORY = re.compile(r'\[e[sb]p[^\]]*\]')


def _names(lost):
    return ', '.join('0x' + v.lstrip('0') if re.fullmatch(r'[0-9a-f]{8}', v) else v for v in lost[:12]) + (' and %d more' % (len(lost) - 12) if len(lost) > 12 else '')


def pairs(ours, retail):
    """The aligned rows: (tag, ours, retail) with None on one side where a row has no partner."""
    m = SequenceMatcher(None, [r.exact for r in ours], [r.exact for r in retail], autojunk=False)
    for tag, i1, i2, j1, j2 in m.get_opcodes():
        if tag == 'equal':
            continue
        a, b = ours[i1:i2], retail[j1:j2]
        inner = SequenceMatcher(None, [r.loose for r in a], [r.loose for r in b], autojunk=False)
        for t, x1, x2, y1, y2 in inner.get_opcodes():
            if t == 'equal':
                yield from ((a[x1 + k], b[y1 + k]) for k in range(x2 - x1))
            else:
                yield from ((x, None) for x in a[x1:x2])
                yield from ((None, y) for y in b[y1:y2])


def shape(rows):
    """(exits, plain jumps, conditional jumps, loops)."""
    text = [x.text.split('    ;')[0] for x in rows]
    back = {m[1] for x, t in zip(rows, text) for m in [re.match(r'j\w+ \+(0x[0-9a-f]+)$', t)] if m and int(m[1], 16) <= x.offset}
    return sum(t.startswith('ret') for t in text), sum(t.startswith('jmp') for t in text), sum(t.startswith('j') and not t.startswith('jmp') for t in text), len(back)


def inputs(rows):
    """The registers that the function reads before it writes them, up to its first call: its arguments in registers."""
    written, read = {'esp', 'ebp'}, set()
    wide = lambda r: r if r.startswith('e') else 'e' + r if len(r) == 2 and r[1] in 'xip' else 'e%sx' % r[0]
    for x in rows:
        t = x.text.split('    ;')[0]
        if t.startswith(('call', 'ret', 'jmp')):
            break
        op, _, rest = t.partition(' ')
        parts = [p.strip() for p in rest.split(',')]
        regs = [[wide(r) for r in re.findall(r'\b(e[a-ds][xip]|[a-ds][xip]|[abcd][hl]|e[sd]i)\b', p)] for p in parts]
        if op == 'push' and '[' not in rest or op == 'xor' and len(parts) == 2 and parts[0] == parts[1]:
            if op == 'xor':
                written.update(regs[0])
            continue
        plain = parts and '[' not in parts[0] and op in ('mov', 'movzx', 'movsx', 'lea', 'pop') or op.startswith('set') and '[' not in rest
        for k, rs in enumerate(regs):
            if k == 0 and plain:
                continue
            read.update(r for r in rs if r not in written)
        if parts and '[' not in parts[0] and op not in ('cmp', 'test', 'push'):
            written.update(regs[0])
    return read & {'eax', 'ebx', 'ecx', 'edx', 'esi', 'edi'}


def diagnosis(ours, retail, r, notes={}):
    if r['match']:
        return 'MATCH: nothing is left. check_all shows whether it holds in the whole game, then submit.', []
    swaps, stack, ours_only, retail_only = collections.Counter(), [], [], []
    for a, b in pairs(ours, retail):
        if a and b:
            x, y = REG.findall(MEMORY.sub('', a.text)), REG.findall(MEMORY.sub('', b.text))
            changed = [(p, q) for p, q in zip(x, y) if p != q]
            swaps.update(changed)
            if not changed:
                stack.append(b)
        else:
            (ours_only if a else retail_only).append(a or b)
    moved = collections.Counter(x.loose for x in ours_only) & collections.Counter(x.loose for x in retail_only)
    calls = lambda rows: collections.Counter(x.text.split('    ;')[0][5:] for x in rows if x.text.startswith('call '))
    fewer, more = calls(retail) - calls(ours), calls(ours) - calls(retail)
    frame = lambda rows: next((int(m[1], 0) for x in rows[:12] for m in [re.match(r'sub esp, (\w+)$', x.text)] if m), 0)
    left_ours = [x for x in ours_only if not moved.get(x.loose)]
    left_retail = [x for x in retail_only if not moved.get(x.loose)]
    out = ['%d rows differ. What they are, in the order to work on them:' % r['dist']]

    chapters = []

    def section(title, facts, chapter):
        chapters.append(chapter)
        out.append('\n%d. %s\n   %s' % (len(chapters), title, '\n   '.join(facts)))
    names = lambda c: ', '.join('%s%s' % (k, ' x%d' % n if n > 1 else '') for k, n in c.most_common(6))
    if fewer or more:
        section('CALLS: other functions are called, or are expanded in place',
                (['retail calls, yours does not: ' + names(fewer)] if fewer else []) + (['yours calls, retail does not: ' + names(more)] if more else []), 'Calls and inlining')
    a, b = shape(ours), shape(retail)
    if a[0] != b[0] or a[1] != b[1] or a[3] != b[3] or abs(a[2] - b[2]) > 1:
        section('SHAPE: the ways through the code differ', ['retail: %d ret, %d jmp, %d conditional jumps, %d loops' % b, 'yours:  %d ret, %d jmp, %d conditional jumps, %d loops' % a], 'Shape')
    if left_ours or left_retail:
        where = lambda rows, notes={}: ', '.join('+%#x %s%s' % (x.offset, x.text.split('    ;')[0], ' (%s)' % notes[x.offset] if x.offset in notes else '') for x in rows[:6])
        section('OPERATIONS: %d only in retail, %d only in yours' % (len(left_retail), len(left_ours)),
                (['only in retail: ' + where(left_retail, notes)] if left_retail else []) + (['only in yours: ' + where(left_ours)] if left_ours else []), 'Operations')
    if frame(ours) != frame(retail) or stack:
        section('STACK: frame %#x, retail %#x; %d rows use another slot' % (frame(ours), frame(retail), len(stack)),
                ['first at ' + ', '.join('+%#x' % x.offset for x in stack[:6])] if stack else ['the sizes differ'], 'Stack')
    if swaps:
        both = {tuple(sorted(k)) for k in swaps if (k[1], k[0]) in swaps}
        section('REGISTERS: %d rows' % sum(swaps.values()),
                ['yours -> retail: ' + ', '.join('%s -> %s x%d' % (*k, n) for k, n in swaps.most_common(8))] +
                (['two values in each other\'s place: ' + ', '.join('%s and %s' % k for k in sorted(both))] if both else []), 'Registers')
    if moved:
        first = next(x for x in retail_only if moved.get(x.loose))
        section('ORDER: %d rows are there, but in another place' % sum(moved.values()), ['first in retail at +%#x: %s' % (first.offset, first.text)], 'Order')
    a, b = inputs(ours), inputs(retail)
    if a != b:
        out.append('\nRetail takes %s, yours %s. That is a result, not a cause: the compiler picks the registers of an internal function\'s arguments when it has placed the values '
                   'of the body. Do not add a calling convention; repair the rest first.' % tuple('arguments in ' + ', '.join(sorted(x)) if x else 'all arguments on the stack' for x in (b, a)))
    if r['dist'] <= 20:
        chapters.append('The last twenty rows')
    return '\n'.join(out), chapters


def chapter(name):
    from . import config
    text = open(os.path.join(config.HOME, 'guides', 'EXPERT.md')).read()
    m = re.search(r'^## %s\n(.*?)(?=^## |\Z)' % re.escape(name), text, re.M | re.S)
    return m[1].strip() if m else ''
