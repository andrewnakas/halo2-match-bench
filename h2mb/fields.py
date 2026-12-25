"""Names the fields that retail reads and writes: which structure a register points to, worked out from the offsets it is used with, the declared types of
globals and pointers, and the program's own structures. A hint for the reader of a listing, not a proof."""
import collections
import re

from . import listing

WIDE = {n: r for r, names in dict(eax='eax ax al ah', ebx='ebx bx bl bh', ecx='ecx cx cl ch', edx='edx dx dl dh', esi='esi si', edi='edi di', ebp='ebp bp', esp='esp sp').items()
        for n in names.split()}
TRUST = 0.8                     # how much it counts that a type is used in the file, in the signature and so on
ALONE = 0x40                    # one single offset tells a type only from here on
SURE = 2                        # from this score on a type is shown
NO_WRITE = {'cmp', 'test', 'push', 'jmp', 'call', 'fld', 'fild', 'fadd', 'fmul', 'fsub', 'fsubr', 'fdiv', 'fdivr', 'fcomp', 'fcom', 'comiss', 'ucomiss', 'fstp', 'fst', 'fistp', 'nop'}


class Use:
    __slots__ = ('row', 'web', 'offset', 'size', 'indexed', 'goes', 'address')

    def __init__(self, **k):
        for n in self.__slots__:
            setattr(self, n, k.get(n))


def uses(code, va, entry_webs=None, stack=None):
    """([Use], {web: global address that it was read from}, {web: size of the records that an index steps over}). A web is one pointer value, through copies and
    additions; labels are joined by the first way there. entry_webs and stack, if given, are filled: {register: its web at the start}, {web: number of the argument on
    the stack that it was read from}."""
    from capstone import CS_ARCH_X86, CS_MODE_32, Cs
    from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_OP_REG
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    md.skipdata = True
    plain = Cs(CS_ARCH_X86, CS_MODE_32)
    plain.skipdata = True
    fresh = iter(range(1, 1 << 30))
    state = {r: (next(fresh), 0) for r in set(WIDE.values())}
    entry, saved, out, roots, dead = dict(state), {}, [], {}, False
    if entry_webs is not None:
        entry_webs.update({r: w for r, (w, _) in state.items()})
    depth = 0                                                    # bytes on the stack since the start, as long as that is known
    times, steps, elements = {}, {}, {}                         # a register that holds an index times so much; a web of records of so many bytes
    for row, i in enumerate(md.disasm(code[:listing.tables_from(code, va, plain)], va)):
        if i.id == 0:
            continue
        if i.address in saved and dead:
            state, times = dict(saved[i.address][0]), dict(saved[i.address][1])
        dead = False
        ops, reg = i.operands, lambda o: WIDE.get(i.reg_name(o.reg)) if o.type == X86_OP_REG else None
        first = reg(ops[0]) if ops else None
        value = None
        for n, o in enumerate(ops):
            if o.type != X86_OP_MEM:
                continue
            base, index = WIDE.get(i.reg_name(o.mem.base) or ''), WIDE.get(i.reg_name(o.mem.index) or '')
            if base in ('esp',) or base == 'ebp' and state['ebp'][0] == -1:
                place = o.mem.disp - depth - 4 if base == 'esp' and depth is not None else o.mem.disp - 8 if base == 'ebp' else -1
                if i.mnemonic == 'mov' and n == 1 and first and o.size == 4 and not index and place >= 0 and place % 4 == 0:
                    value = next(fresh), 0
                    if stack is not None:
                        stack[value[0]] = place // 4
                continue
            scale = o.mem.scale
            if base and index and scale == 1 and base in times and index not in times:           # [index*16 + pointer]
                base, index = index, base
            if not base:
                if not index and i.mnemonic == 'mov' and n == 1 and first:
                    value = next(fresh), 0
                    roots[value[0]] = o.mem.disp & 0xffffffff
                continue
            w, d = state[base]
            step = times.get(index, 1) * scale if index else 0
            if step > 8 or step and index in times and step > 2:                      # one record of an array: a pointer of its own
                key, whole = (w, d, state[index][0], step), roots.get(w) if not d else None
                w, d = elements.setdefault(key, next(fresh)), 0
                steps[w] = step
                if whole:
                    roots[w] = whole
            u = Use(row=row, web=w, offset=o.mem.disp + d, size=o.size, indexed=bool(index) and w not in steps, goes=None, address=i.mnemonic == 'lea')
            if i.mnemonic == 'mov' and n == 1 and first and o.size == 4:
                value = next(fresh), 0
                u.goes = value[0]
            if i.mnemonic == 'lea' and (not index or w in steps):
                value = w, d + o.mem.disp
            out.append(u)
        if i.mnemonic == 'mov' and first and len(ops) == 2:
            if first == 'ebp' and reg(ops[1]) == 'esp':
                value = -1, 0
            elif reg(ops[1]) and ops[1].size == 4:
                value = state[reg(ops[1])]
        elif i.mnemonic in ('add', 'sub') and first and ops[1].type == X86_OP_IMM and ops[0].size == 4:
            value = state[first][0], state[first][1] + (ops[1].imm if i.mnemonic == 'add' else -ops[1].imm)
        elif i.mnemonic == 'add' and first and reg(ops[1]):
            value = next(fresh), 0
            step = max(times.get(first, 0), times.get(reg(ops[1]), 0))
            if step > 2:
                steps[value[0]] = step
        scale = None
        if first and len(ops) > 1:
            other, m = reg(ops[1]), ops[1].mem if ops[1].type == X86_OP_MEM else None
            if i.mnemonic == 'and' and ops[1].type == X86_OP_IMM and ops[1].imm & 0xffffffff == 0xffff or i.mnemonic in ('movzx', 'movsx'):
                scale = 1
            elif i.mnemonic == 'mov' and other:
                scale = times.get(other)
            elif i.mnemonic == 'shl' and ops[1].type == X86_OP_IMM:
                scale = times.get(first, 1) << (ops[1].imm & 31)
            elif i.mnemonic == 'imul':
                scale = next((times.get(reg(ops[1]) or first, 1) * o.imm for o in ops[1:] if o.type == X86_OP_IMM), None)
            elif i.mnemonic == 'lea' and m.index:
                b, x = WIDE.get(i.reg_name(m.base) or ''), WIDE.get(i.reg_name(m.index))
                if b == x or not b:
                    scale = times.get(x, 1) * (m.scale + bool(b))
                elif b in times and x in times and state[b][0] == state[x][0]:
                    scale = times[b] + times[x] * m.scale
        if depth is not None:
            if i.mnemonic == 'push':
                depth += 4
            elif i.mnemonic == 'pop':
                depth -= 4
            elif first == 'esp':
                depth = depth + (ops[1].imm if i.mnemonic == 'sub' else -ops[1].imm) if i.mnemonic in ('sub', 'add') and ops[1].type == X86_OP_IMM else None
            elif i.mnemonic == 'call' or i.mnemonic.startswith('j'):
                depth = None                                     # who takes the arguments away is not known
        if i.mnemonic == 'call':
            for r in ('eax', 'ecx', 'edx'):
                state[r] = next(fresh), 0
                times.pop(r, None)
        elif first and i.mnemonic not in NO_WRITE and not i.mnemonic.startswith('j'):
            state[first] = value or (next(fresh), 0)
            times.pop(first, None)
            if scale and 0 < scale < 1 << 20:
                times[first] = scale
        if i.mnemonic.startswith('j') and ops and ops[0].type == X86_OP_IMM:
            saved.setdefault(ops[0].imm, (dict(state), dict(times)))
            dead = i.mnemonic == 'jmp'
        elif i.mnemonic in ('ret', 'jmp'):
            dead, state, times = True, dict(entry), {}
    return out, roots, steps


def arguments(signature, entry_webs, stack, found):
    """{web: type} of the arguments and `this`, from the declaration: those on the stack in their order, `this` in ecx, and a single argument in a single register."""
    out = {}
    m = re.search(r'(?:(\w+)::)?~?\w+\s*\(([^)]*)\)', signature or '')
    if not m:
        return out
    if m[1] and 'ecx' in entry_webs:
        out[entry_webs['ecx']] = m[1]
    types = []
    for p in (m[2].split(',') if m[2].strip() not in ('', 'void') else []):
        q = re.match(r'\s*(?:const\s+|struct\s+)*(\w+)(?:\s+const)?\s*\*\s*(?:const\s+)?\w*\s*$', p)
        types.append(q[1] if q else None)
    for w, k in stack.items():
        if k < len(types) and types[k]:
            out[w] = types[k]
    used = {w for w in entry_webs.values() if any(u.web == w for u in found)}
    if len(types) == 1 and types[0] and not m[1] and not stack and len(used) == 1:
        out[used.pop()] = types[0]
    return out


def solve(found, roots, steps, layouts, prior, global_types, pointee, given=None):
    """{web: (type, score)}. prior: {type: how likely it is here, 0 to 3}. global_types: {address: type it points to}. pointee(declaration, name): the type, or None."""
    by = collections.defaultdict(list)
    for u in found:
        by[u.web].append(u)
    fields = {}
    for t in prior:
        r = layouts.of(t)
        if r and r[0] >= 4:
            at = collections.defaultdict(list)
            for o, s, c, n, d in r[2]:
                at[o].append((s, c, n, d))
            fields[t] = r[0], at, sorted(at)

    def fit(t, us):
        size, at, _ = fields[t]
        total, good = 0, 0
        if us[0].web in steps:
            step = steps[us[0].web]
            total, good = (2.0, 1.0) if size == step else (0, 0) if us[0].web not in steps or step % size == 0 and size > 8 else (-1.0, 0)
        for o, s in {(u.offset, u.size if not u.address else 0) for u in us}:
            if o < 0 or o >= size:
                total -= 1.5
                continue
            here = at.get(o)
            if here and (not s or any(s == x[0] or s == x[0] * x[1] for x in here)):
                w = 0.4 if o == 0 else 0.8 if o < 0x10 else 1.0
                total += w
                good += w
            else:
                total += 0.2 if here else -0.5
        return total, good
    known = {w: global_types[a] for w, a in roots.items() if a in global_types and global_types[a] in fields and steps.get(w, fields[global_types[a]][0]) == fields[global_types[a]][0]}
    known.update({w: t for w, t in (given or {}).items() if t in fields})
    out, sure = {}, set()
    for _ in range(4):
        for w, us in by.items():
            if w in sure or w == -1:
                continue
            best = None
            for t in ([known[w]] if w in known else fields):
                total, good = fit(t, us)
                if w in known:
                    best = (total + 3, t) if total > -2 else None
                    sure.add(w)
                    break
                offsets = {u.offset for u in us}
                if len(offsets) < 2 and w not in steps and max(offsets) < ALONE:
                    continue
                if good >= 1.8 or good >= 0.8 and prior[t] >= 1.5:
                    s = total + TRUST * prior[t]
                    if best is None or s > best[0]:
                        best = s, t
            if best:
                out[w] = best[1], best[0]
            else:
                out.pop(w, None)
        grown = False
        for u in found:                                                      # a field that is a pointer types what was read from it
            if u.goes and u.web in out and u.goes not in known and not u.indexed:
                for s, c, n, d in fields[out[u.web][0]][1].get(u.offset, ()):
                    t = pointee(d, n)
                    if t in fields:
                        known[u.goes] = t
                        grown = True
        if not grown:
            break
    return out, fields


def name_of(fields, t, offset, size, pointer=False):
    """The field at an offset: 'name', 'name[2]' or 'name+4'; the smallest that fits. pointer: something is read through its value."""
    whole, at, order = fields[t]
    here = [x for x in at.get(offset, ()) if x[2]]
    if here:
        exact = [x for x in here if x[0] == size]
        leaf = max(exact or here, key=lambda x: (x[0] == size, pointer and '*' in x[3], 'byte *' in x[3], x[2].count('.'), not x[2].endswith('.n')))
        return leaf[2]
    for o in reversed([o for o in order if o < offset]):
        for s, c, n, d in sorted(at[o], key=lambda x: x[0] * x[1]):
            if n and o + s * c > offset:
                k, rest = divmod(offset - o, s)
                return n + ('[%d]' % k if c > 1 else '') + ('+%#x' % rest if rest else '')
        if offset - o > 0x2000:
            break
    return None


def layouts_of(source, rel):
    """The types as one file sees them: its own come before others of the same name."""
    from . import layout
    return layout.Layouts({**source.types, **source.own.get(rel, {})}, source.typedefs)


def of_task(ref, source, near, rows):
    """For the task of a run: ({row's offset: 'type.field'}, [(type, file, size, [(offset, declaration)])]), the types in the order of their score. source: kit.Source of
    its workspace. near: text whose types are likely (signature, callees, helpers). rows: the masked rows of retail."""
    from . import examples, workspace
    import os
    rel = ref.cut.source
    path = os.path.join(ref.work, rel)
    text = workspace.read(path) if os.path.exists(path) else ''
    count = collections.Counter(re.findall(r'\b(\w+)(?:\s+const)?\s*\*', text))
    layouts, prior = layouts_of(source, rel), {}
    types = layouts.types
    for t, (file, _) in types.items():
        if file == rel or file.endswith('.h'):
            prior[t] = (file == rel) + 0.5 * (count[t] > 0) + 0.25 * (count[t] > 5) + 0.75 * (count[t] > 20)
    for t in set(re.findall(r'\w+', near)) & set(prior):
        prior[t] += 1.5

    def pointee(declaration, name):
        m = re.search(r'(\w+)(?:\s+const)?\s*\*\s*(?:const\s+)?%s\b' % re.escape(name.split('.')[-1]), declaration)
        return m[1] if m else None
    retail = examples.Retail(ref.cfg)
    entry, stack = {}, {}
    found, roots, steps = uses(retail.read(ref.va, ref.task['size']), ref.va, entry, stack)
    solved, known = solve(found, roots, steps, layouts, prior, source.points_to(), pointee, arguments(ref.cut.signature, entry, stack, found))
    notes, touched, score, through = {}, collections.defaultdict(dict), {}, {u.web for u in found}
    for u in found:
        if u.web not in solved or solved[u.web][1] < SURE:
            continue
        t = solved[u.web][0]
        name = name_of(known, t, u.offset, u.size, u.goes in through)
        if name:
            notes[rows[u.row].offset] = '%s.%s' % (t, name)
            score[t] = max(score.get(t, 0), solved[u.web][1])
            for o in reversed([o for o in known[t][2] if o <= u.offset]):
                whole = [d + ('   (%s)' % n if '.' in n else '') for s, c, n, d in known[t][1][o] if o + s * c > u.offset]
                if whole:
                    touched[t][o] = min(whole, key=len)
                    break
    return notes, [(t, types[t][0], known[t][0], sorted(touched[t].items())) for t in sorted(score, key=lambda t: -score[t])]
