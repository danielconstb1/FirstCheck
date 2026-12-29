"""Compiled S7-300/400 block code (MC7) -> STL instructions with English mnemonics. Read-only.

decode(code) gives [Ins]. An unknown byte pattern gives op '?' : the network is then shown as incomplete, never guessed.
"""
import struct
from collections import namedtuple

# op, area ('I','Q','M','DBX','DIX','L','T','C','#','P', 'const', ''), byte/number, bit, size, index register, jump target, call parameters
Ins = namedtuple('Ins', 'at size op area n bit width reg target params')
AREA = {1: 'I', 2: 'Q', 3: 'M', 4: 'DB', 5: 'DI', 6: 'L'}
WIDTH = {1: 'B', 2: 'W', 3: 'D'}
PAIR = {0x00: ('A', 'AN'), 0x01: ('O', 'ON'), 0x05: ('X', 'XN'), 0x09: ('S', 'R'), 0x49: ('FP', 'FN')}
BY_NUMBER = {0x02: ('L', 'T'), 0x04: ('FR', 'T'), 0x0C: ('LC', 'T'), 0x14: ('SF', 'T'), 0x1C: ('SE', 'T'), 0x24: ('SD', 'T'), 0x2C: ('SS', 'T'),
             0x34: ('SP', 'T'), 0x3C: ('R', 'T'), 0x42: ('L', 'C'), 0x44: ('FR', 'C'), 0x4C: ('LC', 'C'), 0x54: ('CD', 'C'), 0x5C: ('S', 'C'),
             0x6C: ('CU', 'C'), 0x7C: ('R', 'C'), 0xB8: ('A', 'C'), 0xB9: ('O', 'C'), 0xBC: ('AN', 'C'), 0xBD: ('ON', 'C'), 0xF8: ('A', 'T'), 0xF9: ('O', 'T'), 0xFC: ('AN', 'T'),
             0xFD: ('ON', 'T'), 0x20: ('OPN', 'DB'), 0x10: ('BLD', ''), 0x11: ('INC', ''), 0x19: ('DEC', ''), 0x29: ('SLD', ''), 0x61: ('SLW', ''),
             0x64: ('RLD', ''), 0x69: ('SRW', ''), 0x71: ('SSD', ''), 0x74: ('RRD', '')}
SHORT = {0x80: 'A', 0x88: 'O', 0x90: 'S', 0x98: '=', 0xA0: 'AN', 0xA8: 'ON', 0xB0: 'R', 0xC0: 'A', 0xC8: 'O', 0xD0: 'S', 0xD8: '=', 0xE0: 'AN', 0xE8: 'ON', 0xF0: 'R'}
COMPARE = {0x20: '>', 0x40: '<', 0x60: '<>', 0x80: '==', 0xA0: '>=', 0xC0: '<='}
MATH = {0: '/I', 1: 'MOD', 2: 'ABS', 3: '/R', 4: '*I', 6: 'NEGR', 7: '*R', 8: 'ENT', 9: '-D', 10: '*D', 11: '-R', 13: '+D', 14: '/D', 15: '+R', 16: 'SIN',
        17: 'COS', 18: 'TAN', 19: 'LN', 20: 'SQRT', 24: 'ASIN', 25: 'ACOS', 26: 'ATAN', 27: 'EXP', 28: 'SQR'}
WORD = {0x06: 'DTR', 0x07: 'NEGD', 0x08: 'ITB', 0x0A: 'DTB', 0x0C: 'BTI', 0x0D: 'INVD', 0x0E: 'BTD', 0x12: 'SLW', 0x13: 'SLD', 0x17: 'RLD', 0x18: 'RLDA',
        0x1A: 'CAW', 0x1B: 'CAD', 0x1C: 'CLR', 0x1D: 'SET', 0x1E: 'ITD', 0x22: 'SRW', 0x23: 'SRD', 0x24: 'SSI', 0x25: 'SSD', 0x27: 'RRD', 0x28: 'RRDA',
        0x2C: 'SAVE', 0x2D: 'NOT', 0x2E: 'PUSH', 0x37: 'AD', 0x3A: 'MCRA', 0x3B: 'MCRD', 0x3C: 'MCR(', 0x3D: ')MCR', 0x3E: 'POP', 0x47: 'OD',
        0x4E: 'LEAVE', 0x57: 'XOD', 0x5C: 'RND', 0x5D: 'RND-', 0x5E: 'RND+', 0x5F: 'TRUNC'}
IMMEDIATE = {0x34: ('AW', 4), 0x36: ('AD', 6), 0x44: ('OW', 4), 0x46: ('OD', 6), 0x54: ('XOW', 4), 0x56: ('XOD', 6)}
JUMP = {0x08: 'JOS', 0x18: 'JO', 0x28: 'JP', 0x48: 'JM', 0x58: 'JUO', 0x68: 'JN', 0x78: 'JNBI', 0x88: 'JZ', 0x98: 'JNB', 0xA8: 'JPZ', 0xB8: 'JCN',
        0xC8: 'JMZ', 0xD8: 'JCB', 0xE8: 'JBI', 0xF8: 'JC'}
FLAG = {0x00: 'OS', 0x10: 'OV', 0x20: '>0', 0x40: '<0', 0x50: 'UO', 0x60: '<>0', 0x80: '==0', 0xA0: '>=0', 0xC0: '<=0', 0xE0: 'BR'}
SIX = 'A', 'AN', 'O', 'ON', 'X', 'XN'
PARAM = {0x90: 'S', 0xBB: 'S', 0x91: 'R', 0xAF: 'R', 0xBF: 'R', 0x92: '=', 0x94: 'FP', 0x95: 'FN', 0xA6: 'L', 0xB6: 'L', 0xC1: 'L', 0xC2: 'L', 0xC3: 'L',
         0xA8: 'FR', 0xB8: 'FR', 0xA9: 'LC', 0xAA: 'SF', 0xAB: 'SE', 0xAC: 'SD', 0xAD: 'SS', 0xAE: 'SP', 0xBA: 'CD', 0xBD: 'CU', 0xC5: 'T', 0xC6: 'T',
         0xC7: 'T', 0xCA: 'L P#', 0xCB: 'L P#', 0xD0: 'UC', 0xD2: 'UC', 0xD8: 'OPN', 0xD9: 'OPN'}
WIDE = {0xE6: ('L', 'T'), 0xE8: ('FR', 'T'), 0xE9: ('LC', 'T'), 0xEA: ('SF', 'T'), 0xEB: ('SE', 'T'), 0xEC: ('SD', 'T'), 0xED: ('SS', 'T'), 0xEE: ('SP', 'T'),
        0xEF: ('R', 'T'), 0xF6: ('L', 'C'), 0xF8: ('FR', 'C'), 0xF9: ('LC', 'C'), 0xFA: ('CD', 'C'), 0xFB: ('S', 'C'), 0xFD: ('CU', 'C'), 0xFF: ('R', 'C'),
        0x72: ('UC', 'FB'), 0x73: ('CC', 'FB'), 0x76: ('UC', 'SFB'), 0x78: ('OPN', 'DB'), 0x79: ('OPN', 'DI')}
INDEXED_OPEN = {0x30: 'M', 0x40: 'DB', 0x50: 'DI', 0x60: 'L'}

def pointer(v):
    """4-byte parameter of an FC call: area byte + bit address. ('M', 10, 3)"""
    area = {0x80: 'P', 0x81: 'I', 0x82: 'Q', 0x83: 'M', 0x84: 'DB', 0x85: 'DI', 0x86: 'L', 0x87: 'V'}.get(v >> 24)
    return (area, (v & 0x7FFFF) >> 3, v & 7) if area and not v & 0xF80000 else ('?', v, 0)

def _one(c, i):
    b, x = c[i], c[i + 1]; w = struct.unpack_from('>H', c, i + 2)[0] if i + 4 <= len(c) else 0
    s = w - 0x10000 if w & 0x8000 else w; d = struct.unpack_from('>I', c, i + 2)[0] if i + 6 <= len(c) else 0
    def r(size, op, area='', n=0, bit=None, width='', reg='', target=None, params=()): return Ins(i, size, op, area, n, bit, width, reg, target, params)
    if b in PAIR and x:
        area = AREA.get((x >> 4) & 7)
        if area and not x & 8: return r(4, PAIR[b][x >> 7], area, w, x & 7, 'X')
    if b == 0x41 and x and AREA.get(x >> 4) and not x & 8: return r(4, '=', AREA[x >> 4], w, x & 7, 'X')
    plain = {(0, 0): 'NOP 0', (1, 0): 'INVI', (5, 0): 'BEC', (9, 0): 'NEGI', (0x41, 0): 'AW', (0x49, 0): 'OW', (0x51, 0): 'XOW', (0x59, 0): '-I', (0x65, 0): 'BE',
             (0x65, 1): 'BEU', (0x79, 0): '+I', (0xBA, 0): 'A(', (0xBB, 0): 'O(', (0xBF, 0): ')', (0xFB, 0): 'O', (0xFF, 0xFF): 'NOP 1', (0xFF, 0xF1): 'AN(',
             (0xFF, 0xF3): 'ON(', (0xFF, 0xF4): 'X(', (0xFF, 0xF5): 'XN(', (0xFB, 0x3C): 'L DBLG', (0xFB, 0x3D): 'L DILG', (0xFB, 0x4C): 'L DBNO',
             (0xFB, 0x4D): 'L DINO', (0xFB, 0x7C): 'CDB', (0x70, 2): 'TAK', (0x70, 6): 'L STW', (0x70, 7): 'T STW'}.get((b, x))
    if plain: return r(2, plain)
    if b in BY_NUMBER: return r(2, BY_NUMBER[b][0], BY_NUMBER[b][1], x)
    if 0x80 <= b < 0xB8: return r(2, SHORT[b & 0xF8], 'M', x, b & 7, 'X')
    if 0xC0 <= b < 0xF8: return r(2, SHORT[b & 0xF8], 'Q' if x & 0x80 else 'I', x & 0x7F, b & 7, 'X')
    if b in (0x0A, 0x0B, 0x12, 0x13, 0x1A, 0x1B): return r(2, 'LT'[b & 1], 'M', x, None, 'BWD'[b >> 4 if b < 0x1A else 2] if b not in (0x1A, 0x1B) else 'D')
    if b in (0x4A, 0x4B, 0x52, 0x53, 0x5A, 0x5B): return r(2, 'LT'[b & 1], 'Q' if x & 0x80 else 'I', x & 0x7F, None, {4: 'B', 5: 'W'}[b >> 4] if b < 0x5A else 'D')
    if b in (0x21, 0x31, 0x39) and x in COMPARE: return r(2, COMPARE[x] + {0x21: 'I', 0x31: 'R', 0x39: 'D'}[b])
    if b == 0x28: return r(2, 'L', 'const', x)
    if b == 0x30: return r(4, 'L', 'const', (x, w))
    if b == 0x38: return r(6, 'L', 'const', (0x100 | x, d))
    if b in (0x1D, 0x3D): return _call(c, i, 'CC' if b == 0x1D else 'UC', 'FC', x, 6)
    if b in (0x55, 0x75): return r(2, 'CC' if b == 0x55 else 'UC', 'FB', x)
    if b == 0x58 and x == 0: return r(4, '+', 'const', (3, w))
    if b == 0x60 and x == 5: return r(6, '+', 'const', (0x103, d))
    if b == 0x60 and x in MATH: return r(2, MATH[x])
    if b == 0x68:
        if x in WORD: return r(2, WORD[x])
        if x in IMMEDIATE: op, n = IMMEDIATE[x]; return r(n, op, 'const', (0, w) if n == 4 else (0x107, d))
        if x & 15 == 1: return r(2, 'SSI', '', x >> 4)
    if b == 0x70 and x in (8, 9, 0x0B): return r(4, {8: 'LOOP', 9: 'JL', 0x0B: 'JU'}[x], target=i + (s + 1) * 4 if x == 9 else i + 2 * s)
    if b == 0x79:
        area = AREA.get((x >> 4) & 7); ops = (('A', 'S'), ('AN', 'R'), ('O', '='), ('ON', '?'), ('X', 'FP'), ('XN', 'FN')); k = x & 7
        if area and k < 6 and ops[k][x >> 7] != '?': return r(4, ops[k][x >> 7], area, w >> 3, w & 7, 'X', 'AR2' if x & 8 else 'AR1')
    if b in (0x7E, 0xBE) and x:
        k = x & 7; hi = x >> 4; area = 'P' if hi == 0 else AREA.get(hi)
        if area and k in (1, 2, 3, 5, 6, 7) and (b == 0xBE or not x & 8):
            op, width = 'LT'[k > 4], WIDTH[k & 3]
            if area == 'P': area = 'PQ' if k > 4 else 'PI'
            return r(4, op, area, w >> 3 if b == 0xBE else w, None, width, ('AR2' if x & 8 else 'AR1') if b == 0xBE else '')
    if b in (0xBA, 0xBB):      # memory-indirect load / transfer
        k = x & 15; area = {0: 'P', 8: 'P'}.get(k) or AREA.get(k & 7); through = AREA.get((x >> 4) & 7)
        if area and through: return r(4, 'LT'[x >> 7], area, 0, None, 'B' if b == 0xBA else 'D' if k & 8 else 'W', f'{through}D {w}')
    if b in (0x51, 0x58, 0x59):      # memory-indirect bit
        area = AREA.get(x & 7); hi = x >> 4; through = AREA.get(hi & 3 | (4 if hi & 4 else 0)) if hi & 7 in (3, 4, 5, 6) else None
        ops = {0x51: ('A', 'O', 'AN', 'ON'), 0x58: ('X', 'S', 'XN', 'R'), 0x59: ('=', 'FP', '?', 'FN')}[b][(x >> 7) * 2 + (x >> 3 & 1)]
        if area and through and ops != '?': return r(4, ops, area, 0, None, 'X', f'{through}D {w}')
    if b == 0xBF:
        through = AREA.get((x >> 4) & 7); hi = x >> 7
        op = {0: 'A', 1: 'AN', 2: 'O', 3: 'ON', 4: 'X', 5: 'XN', 6: 'L', 8: 'FR', 9: 'LC', 10: ('SF', 'CD')[hi], 11: ('SE', 'S')[hi], 12: 'SD', 13: ('SS', 'CU')[hi], 14: 'SP', 15: 'R'}.get(x & 15)
        if op and through: return r(4, op, 'TC'[hi], 0, None, '', f'{through}W {w}')
    if b == 0xFB:
        if x < 0x10 and x & 3: return r(4, 'LT'[x >> 2 & 1], '[AR]', w, None, WIDTH[x & 3], 'AR2' if x & 8 else 'AR1')
        if 0x10 <= x < 0x20 and x & 7 < 6: return r(4, SIX[x & 7], '[AR]', w, None, 'X', 'AR2' if x & 8 else 'AR1')
        if 0x20 <= x < 0x30 and x & 7 in (0, 1, 2, 4, 5): return r(4, {0: 'S', 1: 'R', 2: '=', 4: 'FP', 5: 'FN'}[x & 7], '[AR]', w, None, 'X', 'AR2' if x & 8 else 'AR1')
        if x in (0x70, 0x71, 0x74): return _call(c, i, 'CC' if x == 0x71 else 'UC', 'SFC' if x == 0x74 else 'FC', w, 8)
        if x in WIDE: return r(4, WIDE[x][0], WIDE[x][1], w)
        for base, area in INDEXED_OPEN.items():
            k = x - base
            if k in (0, 1): return _call(c, i, 'UC' if k == 0 else 'CC', 'FC', 0, 8, f'{area}W {w}')
            if k in (2, 3): return r(4, 'UC' if k == 2 else 'CC', 'FB', 0, reg=f'{area}W {w}')
            if k in (8, 9): return r(4, 'OPN', 'DB' if k == 8 else 'DI', 0, reg=f'{area}W {w}')
        k = x & 7
        if x >> 4 in (8, 10, 11) and k < 6 and not x & 8: return r(4, SIX[k], '#', w // 2 - 1, width='X')
        if x in PARAM: return r(8 if x in (0xD0, 0xD2) else 4, PARAM[x], '#', w // 2 - 1)
        if 0xE0 <= x < 0xE6: return r(4, SIX[k], 'T', w)
        if 0xF0 <= x < 0xF6: return r(4, SIX[k], 'C', w)
    if b == 0xFE:
        one = {1: 'LAR1 AR2', 4: 'LAR1', 5: 'TAR1', 6: '+AR1', 8: 'CAR', 9: 'TAR1 AR2', 12: 'LAR2', 13: 'TAR2', 14: '+AR2'}.get(x)
        if one: return r(2, one)
        if x in (2, 10): return r(4, '+AR1' if x == 2 else '+AR2', 'const', (4, w))
        if x in (3, 11): return r(6, 'LAR1' if x == 3 else 'LAR2', 'const', (0x104, d))
        if x >> 4 in (3, 4, 5, 6) and x & 3 == 3: return r(4, {3: 'LAR1', 7: 'TAR1', 11: 'LAR2', 15: 'TAR2'}[x & 15], AREA[x >> 4], w, None, 'D')
        if x >> 4 in (12, 13, 14): return r(2, 'SRD', '', x - 0xC0)
    if b == 0xFF:
        if x in JUMP: return r(4, JUMP[x], target=i + 2 * s)
        if x & 0xF0 in FLAG and x & 15 < 6: return r(2, SIX[x & 15], 'flag', FLAG[x & 0xF0])
    return r(2, '?', '', (b, x))

def _call(c, i, op, kind, n, head, reg=''):
    """A call is followed by a jump over its 4-byte parameters."""
    if c[i + head - 4:i + head - 2] != b'\x70\x0b': return Ins(i, head - 4, op, kind, n, None, '', reg, None, ())
    k = struct.unpack_from('>H', c, i + head - 2)[0] // 2 - 1
    if not 0 <= k <= 200 or i + head + 4 * k > len(c): return Ins(i, 2, '?', '', (c[i], c[i + 1]), None, '', '', None, ())
    return Ins(i, head + 4 * k, op, kind, n, None, '', reg, None, tuple(struct.unpack_from(f'>{k}I', c, i + head)))

def decode(code):
    code = bytes(code); out = []; i = 0
    while i + 1 < len(code):
        p = _one(code, i); out.append(p); i += p.size
    return out

def constant(v):
    """Text of a constant, in English STL notation."""
    if isinstance(v, int): return f'B#16#{v:X}'
    kind, x = v
    if kind == 0x03: return str(x - 0x10000 if x & 0x8000 else x)
    if kind == 0x103: return 'L#' + str(x - 0x100000000 if x & 0x80000000 else x)
    if kind == 0x0C: return 'S5T#' + s5time(x)
    if kind == 0x08: return f'C#{x:X}'
    if kind == 0x02: return f'2#{x:b}'
    if kind == 0x101: return f"{struct.unpack('>f', struct.pack('>I', x))[0]:.6g}"
    if kind == 0x104 or kind == 0x04:
        a = {0x81: 'I', 0x82: 'Q', 0x83: 'M', 0x84: 'DBX', 0x85: 'DIX', 0x86: 'L'}.get(x >> 24, ''); x &= 0xFFFFFF
        return f"P#{a + ' ' if a else ''}{x >> 3}.{x & 7}"
    if kind in (0x05, 0x105): return repr(x.to_bytes(4 if kind > 0xFF else 2, 'big').decode('latin1'))
    if kind == 0x109: return f'T#{x}MS'
    return f"{'DW' if kind > 0xFF else 'W'}#16#{x:X}"

def s5time(x):
    ms = (x >> 8 & 15) * 100 + (x >> 4 & 15) * 10 + (x & 15); ms *= (10, 100, 1000, 10000)[x >> 12 & 3]
    parts = []
    for unit, k in (('H', 3600000), ('M', 60000), ('S', 1000), ('MS', 1)):
        if ms >= k: parts.append(f'{ms // k}{unit}'); ms %= k
    return ''.join(parts) or '0MS'
