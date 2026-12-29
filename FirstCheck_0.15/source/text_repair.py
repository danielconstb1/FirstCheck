"""Repair letters (Swedish å ä ö, German ä ö ü ß) that LADDER-III ANSI exports replaced by U+FFFD.

Each lost letter is chosen only when one candidate is clearly supported by a known word:
1. words from the machine's own HMI texts (*.msgxml), 2. a bundled Swedish word list.
Compound words are scored by the best known word around the lost letter (e.g. 'spänning'
inside 'styrsp?nning'). Otherwise the character is left as it is. Never invents text.
"""
import re
from pathlib import Path

LOST = '\ufffd'
LANG_LETTERS = {'sv': 'åäö', 'de': 'äöüß'}
LETTERS = LANG_LETTERS['sv']
_BASE = {}

def _base_vocab(lang='sv'):
    if lang not in _BASE:
        _BASE[lang] = {}
        p = Path(__file__).with_name(f'{lang}_words.txt')
        if p.exists():
            for line in p.read_text(encoding='utf-8').splitlines():
                if line and not line.startswith('#'):
                    w, z = line.split('\t'); _BASE[lang][w] = float(z)
    return _BASE[lang]

def build_vocab(texts=(), lang='sv', project_texts=()):
    """texts: the machine's HMI texts (exact, strongest). project_texts: other comments of the same
    project; their intact words are counted, so the plant's own wording breaks ties (för vs får)."""
    import math
    letters = LANG_LETTERS[lang]
    v = dict(_base_vocab(lang)); v['__letters__'] = letters
    terms = Path(__file__).with_name(f'{lang}_machine_terms.txt')
    if terms.exists():
        for line in terms.read_text(encoding='utf-8').splitlines():
            if line and not line.startswith('#'): v[line.strip().lower()] = max(v.get(line.strip().lower(), 0), 7.0)
    counts = {}
    for t in project_texts:
        for w in re.findall(r'[A-Za-zÅÄÖåäöÜüß]+', t):
            w = w.lower()
            if any(c in w for c in letters): counts[w] = counts.get(w, 0) + 1
    for w, n in counts.items():
        v[w] = max(v.get(w, 0), 6.5 + math.log10(n + 1))    # seen intact in this project
    for t in texts:
        for w in re.findall(r'[A-Za-zÅÄÖåäöÜüß]+', t):
            w = w.lower()
            if any(c in w for c in letters): v[w] = max(v.get(w, 0), 8.0 + math.log10(counts.get(w, 0) + 1))
    return v

def _cover(w, p, vocab):
    german = vocab.get('__letters__') == LANG_LETTERS['de']
    """(length, frequency) of the longest known word in w that covers position p."""
    best = (0, 0.0)
    for i in range(p + 1):
        for j in range(p + 1, len(w) + 1):
            if (j - i) < 4 and not (i == 0 and j == len(w)) and not (german and j == len(w) and j - i == 3): continue
            # short pieces only as whole words (German: also a 3-letter end of a compound, e.g. -tür)
            if w[i:j] in vocab: best = max(best, (j - i, vocab[w[i:j]]))
    return best

def repair_word(word, vocab):
    """Try every å/ä/ö combination; keep a letter only where it is clearly supported."""
    if LOST not in word: return word
    letters = vocab.get('__letters__', LETTERS)
    w0 = word.lower(); pos = [i for i, c in enumerate(w0) if c == LOST]
    if len(pos) > 4: return word
    from itertools import product
    scored = {}
    for combo in product(letters, repeat=len(pos)):
        w = list(w0)
        for p, l in zip(pos, combo): w[p] = l
        w = ''.join(w)
        cov = [_cover(w, p, vocab) for p in pos]
        scored[combo] = (sum(c[0] for c in cov), sum(c[1] for c in cov), cov)
    best = max(scored, key=lambda k: scored[k][:2])
    out = list(word)
    for k, p in enumerate(pos):
        length, freq = scored[best][2][k]
        if length == 0: continue
        ambiguous = False
        for l in letters:
            if l == best[k]: continue
            alt = best[:k] + (l,) + best[k + 1:]
            al, af = scored[alt][2][k]
            if al == length and freq - af < 1.0: ambiguous = True
        if not ambiguous:
            # first letter of a German word: nouns are capitalised; Swedish keeps the case of the word start
            out[p] = best[k].upper() if p == 0 and (letters == LANG_LETTERS['de'] or word[1:2].isupper()) else best[k]
    return ''.join(out)

def repair(text, vocab):
    if not text or LOST not in text: return text
    return re.sub(r'[A-Za-zÅÄÖåäöÜüß\ufffd]+', lambda m: repair_word(m.group(0), vocab), text)

SV_HINTS = {'och','ej','är','på','till','av','vid','med','för','inte','vald','valt','fel','eller','från','begärt','kanal','öppen','stängd','kör'}
DE_HINTS = {'eine','einer','des','im','nach','vor','wird','werden','bitte','anforderung','entriegelt','verriegelt','und','nicht','der','die','das','ist','auf','mit','zu','schliessen','öffnen','fehler','angefordert','aus','ein','bei','vom','von','für','betätigt'}

def guess_language(text, default):
    text = re.sub(r"\b[A-Za-z0-9]{2,6}:", ' ', text)   # module prefixes like 'MED:', 'MCG:' are not words
    words = {w.lower() for w in re.findall(r'[A-Za-zÅÄÖåäöÜüß]+', text)}
    sv, de = len(words & SV_HINTS), len(words & DE_HINTS)
    if re.search(r'[åÅ]', text): sv += 2
    if re.search(r'[üÜß]', text): de += 2
    return 'sv' if sv > de else 'de' if de > sv else default

def repair_symbol(detail, vocabs):
    """Symbol detail "NAME 'comment 1' 'comment 2'". Language per comment from its own words
    (default: comment 1 Swedish/English, comment 2 German)."""
    if LOST not in detail: return detail
    parts = re.split(r"('(?:[^']*)')", detail)
    k = 0
    for i, part in enumerate(parts):
        if part.startswith("'") and part.endswith("'") and len(part) >= 2:
            lang = guess_language(part, 'sv' if k == 0 else 'de')
            parts[i] = repair(part, vocabs[lang]); k += 1
    return ''.join(parts)
