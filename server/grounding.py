"""Deterministic help around the language model, so correctness does not rest on the model alone.

- Tables: the matching row (and column) is found by code and handed to the model first.
- Percent rules ("reduce by 25 percent"): the arithmetic is done by code and offered to the model.
- Checking: every number in an answer must exist in the sources or in that arithmetic;
  anything else is reported so the app can flag it instead of showing it as fact.
- Tanglish: the answer is produced in English first, then reworded; the values must survive.

The guiding rule for the table matcher: when it is not sure, it says nothing. A missing hint costs
a little accuracy; a wrong "this is the row" hint puts a wrong number in front of an engineer.
"""
import functools
import re

NUM = r"\d+(?:\.\d+)?"
_NUMBER = re.compile(r"(?<![\w.,])(?:-|minus\s+)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", re.I)
_UNITS = {"in": "inch", "inches": "inch", '"': "inch", "nps": "inch", "°c": "c", "degc": "c", "deg": "c", "degrees": "c",
          "degree": "c", "celsius": "c", "metre": "m", "metres": "m", "meter": "m", "meters": "m", "millimetre": "mm",
          "millimetres": "mm", "millimeter": "mm", "millimeters": "mm", "hours": "h", "hour": "h", "hrs": "h", "hr": "h",
          "lb": "#", "lbs": "#", "nb": "dn", "sch": "schedule", "microns": "micron", "µm": "micron", "barg": "bar", "bara": "bar", "psig": "psi", "psia": "psi"}
_LE, _LT = r"(?:up\s*to|upto|≤|<=|=<|max(?:imum)?|not more than|not exceeding|to)", r"(?:<|below|under|less than|smaller than)"
_GE, _GT = r"(?:≥|>=|=>|min(?:imum)?|not less than|at least|from)", r"(?:>|above|over|more than|greater than|exceeding|larger than)"


_FRACS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875, "⅓": 1 / 3, "⅔": 2 / 3}


# Engineers write the same thing two ways. Each group is searched for, and counted as covered, together.
ALIASES = [("od", "outside diameter", "outer diameter"), ("id", "inside diameter", "inner diameter"),
           ("nps", "nominal pipe size"), ("dn", "diameter nominal", "nominal diameter"), ("nb", "nominal bore"),
           ("wt", "wall thickness"), ("sch", "schedule"), ("cs", "carbon steel"), ("ss", "stainless steel"),
           ("las", "low alloy steel"), ("hydro test", "hydrotest", "hydrostatic test", "hydrostatic testing"),
           ("temp", "temperature"), ("erw", "electric resistance welding"), ("saw", "submerged arc welding"),
           ("efw", "electric fusion welding"), ("ndt", "nde", "non-destructive testing", "non destructive testing"),
           ("pwht", "post weld heat treatment"), ("pmi", "positive material identification"),
           ("igc", "intergranular corrosion"), ("hic", "hydrogen-induced cracking", "hydrogen induced cracking"),
           ("rt", "radiography", "radiographic"), ("ut", "ultrasonic"), ("mt", "magnetic particle"),
           ("pt", "dye penetrant", "liquid penetrant"), ("p&id", "piping and instrumentation diagram")]


def expand(text):
    """The text plus the other ways of writing whatever abbreviations or full names it contains."""
    low = " " + re.sub(r"[^a-z0-9&-]+", " ", text.lower()) + " "
    extra = [a for group in ALIASES if any(" %s " % a in low for a in group) for a in group if " %s " % a not in low]
    return text + (" " + " ".join(extra) if extra else "")


_NOT_UNITS = {"pipe", "pipes", "size", "sizes", "nominal", "line", "lines", "of", "for", "the", "is", "as", "per", "and", "or"}


def signs(text):
    """One way of writing minus and degrees: "\u221240 C", "- 40 C", "\u201340 \u00b0C" and "-40 deg C" are all "-40 C"."""
    text = re.sub(r"(?i)(?:\s*[\u00b0\u00ba]|\s*\bdeg(?:rees?)?\b\.?|(?<=\d)deg)\s*(?:([cf])\b|(cels)ius\b|(fahr)enheit\b)",
                  lambda m: " " + (m.group(1) or m.group(2) or m.group(3))[0].upper(), text)
    text = re.sub(r"(?i)\bfahrenheit\b", "F", text)
    text = re.sub(r"(^|[^\d\s.)])(\s*)\u2212\s*(?=\d)", r"\1\2-", text)
    text = re.sub(r"(?i)(^|[\s(])\u2013(?=\d+(?:\.\d+)?\s*[cf]\b)", r"\1-", text)
    # A dash with spaces is a minus only after a word that needs a number: "at - 40 C", not "stress - 200 C".
    return re.sub(r"(?i)\b(at|of|below|above|to|than|under|over|for)\s+[\u2013-]\s+(?=\d+(?:\.\d+)?\s*[cf]\b)", r"\1 -", text)


def unclear_sign(question):
    """"Allowable stress - 200 C": a dash or a minus? Nobody can tell, so no value is looked up."""
    return bool(re.search(r"(?i)[a-z)]\s+[\u2013-]\s+\d+(?:\.\d+)?\s*[cf]\b", re.sub(r"(?i)\d\s*[cf]\s+[\u2013-]\s+\d", "", signs(question))))


def bounds(question):
    """"not exceeding 15 m", "not more than 15 m" -> "up to 15 m"; "not less than 15 m" -> "at least 15 m"."""
    question = re.sub(r"(?i)\b(?:not|no)\s+(?:be\s+)?(?:exceeding|exceed|more than|greater than|larger than|above|over)\b", "up to", question)
    return re.sub(r"(?i)\b(?:not|no)\s+(?:be\s+)?(?:less than|smaller than|below|under)\b", "at least", question)


def _frac(text):
    """Pipe sizes are written as fractions: "1 ½", "1½", "1-1/2", "3/4". They become 1.5, 0.75 so they can be compared."""
    def dec(whole, part):
        return ("%.4f" % (float(whole or 0) + part)).rstrip("0").rstrip(".")
    text = re.sub(r"(?<![\d./])(?:(\d+)[ -])?(\d{1,2})/(\d{1,2})(?![\d/.])",
                  lambda m: dec(m.group(1), int(m.group(2)) / int(m.group(3))) if 0 < int(m.group(2)) < int(m.group(3)) else m.group(0), text)
    text = re.sub(r"(?:(?<![\d.])(\d+)\s?)?([%s])" % "".join(_FRACS), lambda m: dec(m.group(1), _FRACS[m.group(2)]), text)
    return signs(bounds(re.sub(r"(\d)(to|and)\b", r"\1 \2", text)))


def _upright(rows):
    """A table laid on its side (sizes run across the top, one quantity per row) turned the usual way,
    so that each size becomes a row that can be matched."""
    if len(rows) < 3:
        return rows
    head, body = rows[0], rows[2:]
    across = [_frac(h) for h in head[1:]]
    numeric = sum(1 for h in across if re.fullmatch(r"\d+(?:\.\d+)?", h))
    if len(head) < 5 or len(body) >= len(head) - 1 or len(body) > 5 or numeric < 0.8 * len(across):
        return rows
    labels = [head[0]] + [r[0] for r in body]
    if len(set(labels)) != len(labels) or any(not l or re.fullmatch(r"[\d.,\s]+", l) for l in labels):
        return rows
    return [labels, ["---"] * len(labels)] + [[head[j]] + [r[j] for r in body] for j in range(1, len(head))]


def fill_down(body):
    """Blank cells at the start of a row belong to the item above: the way a merged size reads in a spreadsheet."""
    out = []
    for r in body:
        n = next((i for i, c in enumerate(r) if str(c or "").strip()), len(r))
        out.append(list(out[-1][:n]) + list(r[n:]) if out and 0 < n < len(r) else r)
    return out


def tokens(text):
    """About how many tokens the PC model needs: every digit and sign is one, a word is one or two."""
    return len(re.findall(r"[^\sA-Za-z]", text)) + int(1.4 * len(re.findall(r"[A-Za-z]+", text)))


def shorten(text, limit):
    """Sources cut to what the PC model can hold: rows that did not match go first, then the longest passage's end.
    The checks still use the full sources."""
    blocks = re.split(r"\n\n(?=\[\d+\] |ARITHMETIC HELP)", text)
    while tokens("\n\n".join(blocks)) > limit:
        i = max(range(len(blocks)), key=lambda i: tokens(blocks[i]))
        lines = blocks[i].split("\n")
        if len(lines) > 2:
            blocks[i] = "\n".join(lines[:-max(1, len(lines) // 10)])
        elif len(blocks[i]) > 200:
            blocks[i] = blocks[i][:len(blocks[i]) * 9 // 10]
        else:
            break
    return "\n\n".join(blocks)


def _num(text):
    return float(re.sub(r"minus\s+", "-", text.lower()).replace(",", ""))


def _unit(word):
    w = word.lower().strip(".,;:()[]°") if word else ""
    return "" if w in _NOT_UNITS else _UNITS.get(w, w)


def _rows(md):
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in md.splitlines() if l.strip().startswith("|")]
    if len(rows) < 3:
        return rows
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    # PDF table detection often leaves empty spacer columns; they carry nothing.
    keep = [i for i in range(width) if any(r[i] for j, r in enumerate(rows) if j != 1)]
    return [[r[i] for i in keep] for r in rows]


def _query_numbers(q):
    """[(value, {unit words next to it})]. "above 15" is nudged just over 15, "below 15" just under."""
    out = []
    for m in _NUMBER.finditer(q):
        before = q[:m.start()].lower()
        if re.search(r"[\d)]\s*$", before) and m.group(0).startswith("-"):
            continue  # the dash of a range such as 50-100, not a minus sign
        v = _num(m.group(0))
        if re.search(_GT + r"\s*$", before):
            v += 1e-6
        elif re.search(_LT + r"\s*$", before):
            v -= 1e-6
        nxt = re.match(r"\s*-?\s*([a-zA-Z#°%\"µ]+)", q[m.end():])  # "4 inch", "4-inch"
        prev = re.search(r"([a-zA-Z#]+)\s*$", before)
        units = {_unit(nxt.group(1))} if nxt else set()
        if nxt and _measure(nxt.group(1)):
            units.add("=" + _measure(nxt.group(1)))  # the unit really given with the number, unlike a word that stands near it
        if prev:
            units.add(_unit(prev.group(1)))
        out.append((v, units - {""}))
    return out


def _range(cell):
    """A cell such as "Up to 15", "< 15", "≥ 15 mm", "3 to 8" or "10 and above" -> a test function, plus its unit."""
    c = re.sub(r"\s+", " ", _frac(cell).lower().strip())
    n = r"((?:-|minus )?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    tail = r"\s*([a-z°#%\"µ]*)$"
    both = r"(?:\s*(?:°\s*)?(?:c|f|mm|cm|m|inch|in|bar|psi|\"))?"
    m = re.fullmatch(r"(?:over|above|>)\s*" + n + both + r"\s*(?:to|-|–|—)\s*" + n + tail, c)
    if m:  # "Over 4 to 8": more than 4, up to and including 8
        a, b = _num(m.group(1)), _num(m.group(2))
        return (lambda v, a=a, b=b: a < v <= b), _unit(m.group(3))
    for pat, test in ((_LE, lambda v, a: v <= a), (_LT, lambda v, a: v < a), (_GE, lambda v, a: v >= a), (_GT, lambda v, a: v > a)):
        m = re.fullmatch(pat + r"\s*" + n + tail, c)
        if m:
            a = _num(m.group(1))
            return (lambda v, a=a, test=test: test(v, a)), _unit(m.group(2))
    m = re.fullmatch(n + r"\s*(?:and above|and over|or more|and more|\+)" + tail, c)
    if m:
        a = _num(m.group(1))
        return (lambda v, a=a: v >= a), _unit(m.group(2))
    m = re.fullmatch(n + both + r"\s*(?:to|-|–|—)\s*" + n + tail, c)
    if m:
        a, b = _num(m.group(1)), _num(m.group(2))
        return (lambda v, a=a, b=b: a <= v <= b), _unit(m.group(3))
    return None, ""


def _label_units(label):
    label = re.sub(r"(?i)\bin\b(?=\s+[a-z])", " ", signs(label))  # "Thickness in mm" is not in inches
    return {_unit(w) for w in re.findall(r"[a-zA-Z#°%\"µ]+", label)} - {""}


def _tokens(text):
    return re.findall(r"[a-z0-9#.]+(?:,\d{3})*", text.lower())


def _is_key(col, cells):
    """Columns a question selects a row BY (pipe size, bolt size, flange rating). Value columns
    (the torque, a "Required"/"Not required" verdict, a description) never select a row."""
    if col == 0:
        return True
    filled = [c for c in cells if c and not re.fullmatch(r"(?i)all|any|-|\u2013|n/?a", c.strip())]
    if not filled:
        return False
    coded = sum(1 for c in filled if _range(c)[0] or (re.search(r"\d", c) and re.search(r"[A-Za-z#]", c) and len(c) <= 14))
    return coded >= 0.6 * len(filled)


_DIMS = {"high": "height", "height": "height", "tall": "height", "long": "length", "length": "length", "deep": "depth",
         "depth": "depth", "wide": "width", "width": "width", "thick": "thickness", "thickness": "thickness",
         "diameter": "diameter", "dia": "diameter", "radius": "radius"}


def other_dimension(question, chunks):
    """The dimension word when the question measures something the table does not: a tank 20 m HIGH, where the table
    goes by DIAMETER in metres and no source has a column for height. None when there is no such clash."""
    low, word = question.lower(), "|".join(_DIMS)
    pairs = [(m.group(1), m.group(2)) for m in re.finditer(NUM + r"\s*-?\s*([a-z]+)\s+(?:in\s+)?(%s)\b" % word, low)]
    pairs += [(m.group(2), m.group(1)) for m in re.finditer(r"\b(%s)\s+(?:of\s+|is\s+)?%s\s*([a-z]+)" % (word, NUM), low)]
    for unit, said in pairs:
        unit, word = _unit(unit), _DIMS[said]
        if not unit:
            continue
        heads = [h for c in chunks if c["kind"] == "table" for h in (_upright(_rows(c["text"])) or [[]])[0]]
        measured = [{_DIMS[w] for w in re.findall(r"[a-z]+", h.lower()) if w in _DIMS} for h in heads if unit in _label_units(h)]
        if any(measured) and not any(word in d for d in measured):
            return said
    return None


_ALIKE = [{"c", "f"}, {"mm", "m", "cm", "inch", "ft"}, {"bar", "psi", "mpa", "kpa"}, {"h", "min", "sec"}]


def _column_measures(label, cells):
    """Units of a column, from its header and its own cells. "Min." at the start of a header is minimum, not minutes."""
    words = _label_units(re.sub(r"(?i)^\s*min\b", "", label)) | {_range(_frac(c))[1] for c in cells}
    return {_measure(w) or w for w in words} & _MEASURES


def foreign_unit(question, head, body, keys):
    """"200 F" when the table goes by Celsius: a value of a kind the table is chosen by, in a unit it does not have."""
    given = _measured(_frac(question))
    own = {i: _column_measures(head[i], [r[i] for r in body]) | ({"inch"} if re.search(r"(?i)\bnps\b", head[i]) else set())
           for i in range(len(head))}
    have = set().union(*(own[i] for i in keys))
    cells = {(i, abs(_num(x))) for r in body for i, c in enumerate(r) for x in re.findall(NUM, _frac(c))}
    for v, u in given:
        if any(u in own[i] and (i, v) in cells for i in own):
            continue  # "the pipe with OD 60.3 mm": looked up the other way round
        kind = next((k for k in _ALIKE if u in k), set())
        if u not in have and any(own[i] & kind and not any(g in own[i] for _, g in given) for i in keys):
            return "%g %s" % (v, u.upper() if u in "cf" else u)
    return ""


def _marks(text):
    """{(kind, value)}: "sch 80", "SCH80" and "schedule 80" are one thing, and so are "class 300", "CL300" and "300#"."""
    low = text.lower()
    out = {("schedule", v) for v in re.findall(r"\bsch(?:edule)?\.?\s*(?:no\.?\s*)?(\d+s?|std|xs|xxs)\b", low)}
    return out | {("class", a or b) for a, b in re.findall(r"\b(?:class|cl|rating)\.?\s*(\d{1,4})\b|\b(\d{3,4})\s?(?:#|lbs?\b)", low)}


def _sized(header):
    """A column headed NPS, NB, DN, Schedule or Class names a size: a row is chosen by it even when it holds bare numbers."""
    return not re.search(r"\d", header) and bool(set(re.findall(r"[a-z]+", header.lower())) & {"nps", "nb", "dn", "schedule", "sch", "class"}
                                                     or re.search(r"(?i)^\s*rating\s*$|flange rating|^\s*(?:fluid\s+)?(?:service|fluid|application|condition)\s*$", header))


def _cell_match(cell, label, qtokens, qnums):
    """2 if this key cell clearly matches the question, 0 if not, None if the question gives a value
    of this column's kind that this cell does not cover. A range with a condition ("20 and over - welded"):
    3 when the question states the condition too, 1 when the size fits but the condition is not confirmed."""
    c = _frac(cell.strip())
    if not c:
        return 0
    named = re.search(r"(?i)\b(sch(?:edule)?|class)\b|^\s*rating\s*$|flange rating", label)
    bare = re.fullmatch(r"\d+s?|std|xs|xxs", c.lower())
    mine = _marks(c) if not bare else {("schedule" if (named.group(1) or "").lower().startswith("sch") else "class", c.lower())} if named else set()
    if len(mine) == 1 and (bare or re.fullmatch(r"(?i)(?:sch(?:edule)?|class|cl)?\.?\s*\d+\s?(?:s|#|lbs?)?", c)):
        said = {m for m in _marks(" ".join(qtokens)) if m[0] == next(iter(mine))[0]}
        return 0 if not said else 2 if mine & said else None
    m = re.match(r"(.*?\S)(?:\s+[-\u2013\u2014]\s+|,\s+)(\D.*)$", c)
    if m and _range(m.group(1))[0]:
        fits, extra = _cell_match(m.group(1), label, qtokens, qnums), _tokens(m.group(2))
        if fits != 2:
            return fits
        stated = extra and all(t.isalpha() and t in qtokens for t in extra) and re.fullmatch(r"[A-Za-z ,-]+", m.group(2))
        return 3 if stated and not set(qtokens) & {"not", "non", "no", "without", "except"} else 1
    test, cell_unit = _range(c)
    units = _label_units(label) | ({cell_unit} if cell_unit else set())
    known = _column_measures(label, [cell])
    fair = lambda us: not known or not any(u[0] == "=" for u in us) or any(u[0] == "=" and u[1:] in known for u in us)
    bound = [v for v, us in qnums if us & units and fair(us)]  # a number may only be compared with a column of its own unit
    if test:
        if not bound:
            return 0
        return 2 if any(test(v) for v in bound) else None
    if re.fullmatch(r"(?:-|minus )?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", c.lower()):
        if not bound:
            return 0
        return 2 if any(abs(v - _num(c)) < 1e-9 for v in bound) else None
    want = _tokens(c)  # words and codes must match as whole tokens: "Class 150" is not "class 1500", "Water" is not "seawater"
    for i in range(len(qtokens) - len(want) + 1):
        if qtokens[i:i + len(want)] == want:
            return 2
    shape = re.sub(r"\d", "9", c.lower())
    if re.search(r"9", shape) and any(re.sub(r"\d", "9", t) == shape and t != c.lower() for t in qtokens):
        return None  # the question names another item of this kind (M30 when the rows are M16, M20, M24)
    return 0


SEVERAL = "Rows that fit the question (it does not say which one, so give each with its condition):"


def _pick(body, results):
    """(rows that fit best, rows that may apply when no single one is certain) from the key-cell matches of each row."""
    sums = [0 if None in res or 1 in res or max(res, default=0) < 2 else sum(res) for res in results]
    best = max(sums, default=0)
    hits = [i for i, s in enumerate(sums) if s == best > 0]
    # The size fits these too, under a condition the question does not state. Only a row whose own condition is stated wins.
    open_rows = [i for i, res in enumerate(results) if None not in res and 1 in res]
    if open_rows and not any(3 in results[i] for i in hits):
        return [], [body[i] for i in sorted(hits + open_rows)]
    return [body[i] for i in hits], [body[i] for i in hits] if len(hits) > 1 else []


def _spanned(question, head, body, keys):
    """The rows an open-ended question reaches: "above 10 m" takes in "Up to 15" as well as "Above 15".
    Empty when it reaches one row only, or names no such bound."""
    qtokens, qnums = _tokens(question), _query_numbers(question)
    ends = []
    for m in re.finditer(r"\b(?:(%s|at least)|(%s|up to|upto))\s*(%s)(?!\s*(?:to|-|\u2013)\s*\d)" % (_GT, _LT, NUM), question.lower()):
        ends.append((_num(m.group(3)), 1 if m.group(1) else -1))
    reached = set()
    for i, r in enumerate(body) if re.search(r"(?i)\b(?:at least|up ?to)\s*\d", question) and ends else ():
        if None not in (res := [_cell_match(r[k], head[k], qtokens, qnums) for k in keys]) and max(res, default=0) >= 2:
            reached.add(i)  # "up to 15" and "at least 15" take in 15 itself
    for v, way in ends:
        limits = {v} | {_num(x) for r in body for i in keys for x in re.findall(NUM, _frac(r[i])) if (_num(x) - v) * way > 0}
        for limit in limits:
            if len(reached) == len(body):
                break
            tried = [(limit + way * 1e-6 if abs(n - v) < 1e-5 else n, us) for n, us in qnums]
            hits, maybe = _pick(body, [[_cell_match(r[i], head[i], qtokens, tried) for i in keys] for r in body])
            reached |= {i for i, r in enumerate(body) if any(r is x for x in hits + maybe)}
    return [body[i] for i in sorted(reached)] if len(reached) > 1 else []


@functools.lru_cache(maxsize=256)  # asked for up to three times per question
def table_text(md, question, max_other=12):
    """A table as labelled rows, with the row (and value) that fits the question put first.
    Returns (text, numeric values of the matched row)."""
    rows = _upright(_rows(md))
    if len(rows) < 3:
        return md, []
    if not all(rows[0]) or len(set(rows[0])) != len(rows[0]):
        names = []
        for i, h in enumerate(rows[0], 1):
            h = h or "Column %d" % i
            names.append(h if h not in names else "%s (column %d)" % (h, i))
        rows = [names] + rows[1:]
    head, body = rows[0], fill_down(rows[2:])
    question = _frac(question)
    qtokens, qnums = _tokens(question), _query_numbers(question)
    # A column headed NPS, NB or DN is a size designation: a row is selected by it even when it holds bare numbers.
    sized = _sized
    keys = [i for i in range(len(head)) if _is_key(i, [r[i] for r in body]) or sized(head[i])]
    line = lambda r: "; ".join("%s: %s" % (h, v) for h, v in zip(head, r) if v)
    results = [[_cell_match(r[i], head[i], qtokens, qnums) for i in keys] for r in body]
    scored = [None if None in res else sum(res) for res in results]
    hits, maybe = _pick(body, results)
    spanned = _spanned(question, head, body, keys) if hits else []
    if spanned:
        hits, maybe = [], spanned
    # A column the question gives a value for, which no row covers, means the table does not answer it.
    asked = {head[i] for i in keys for r in body if _cell_match(r[i], head[i], qtokens, qnums) != 0}
    out_of_range = [h for h in asked if not any(_cell_match(r[keys_i], h, qtokens, qnums)
                                                 for r in body for keys_i in [head.index(h)])]
    # The same for columns headed by a range ("Up to 200 C", "201 to 400 C"): 450 C is in none of them.
    spans = []
    for i, h in enumerate(head):
        m = None if i in keys else re.match(r"(.*?\d)\s*([a-zA-Z°]{1,3})?\s*(?:\(.*\))?\s*$", h)
        test = _range(m.group(1))[0] if m and m.group(2) else None
        if test:
            spans.append((h, test, _unit(m.group(2))))
    given = [v for v, us in qnums if us & {u for _, _, u in spans}]
    if len(spans) >= 2 and given and not any(test(v) for v in given for _, test, _ in spans):
        out_of_range.append("%g %s" % (given[0], spans[0][2].upper()))
    if foreign_unit(question, head, body, keys):
        out_of_range.append(foreign_unit(question, head, body, keys))
    values, out = [], []
    if len(hits) == 1 and not out_of_range:
        hit = hits[0]
        out.append("Row that matches the question:")
        out.append("- " + line(hit))
        values = [_num(v) for i, v in enumerate(hit) if i not in keys and re.fullmatch(r"-?[\d,]+(?:\.\d+)?", v)]
        cols = []  # value columns whose header is itself a range ("201 to 400 C (mm)")
        for i, h in enumerate(head):
            if i in keys:
                continue
            m = re.match(r"(.*?\d)\s*([a-zA-Z°]{1,3})?\s*(?:\(.*\))?\s*$", h)
            test = _range(m.group(1))[0] if m else None
            if test and m.group(2) and any(test(v) for v, us in qnums if _unit(m.group(2)) in us):
                cols.append(i)
        if len(cols) == 1:  # show only the cell that answers the question, so no neighbouring value can be picked up
            i = cols[0]
            out[-1] = "- " + "; ".join("%s: %s" % (head[k], hit[k]) for k in keys if hit[k]) + "; %s: %s" % (head[i], hit[i])
            out.append("Value that answers the question: %s" % hit[i])
            values = [_num(hit[i])] if re.fullmatch(r"-?[\d,]+(?:\.\d+)?", hit[i]) else values
        others = [r for r in body if r is not hit]
        out.append("Other rows of the same table (do not use them for this question):")
        out += ["- " + line(r) for r in others[:max_other]]
        if len(others) > max_other:
            out.append("- (%d more rows not shown)" % (len(others) - max_other))
    else:
        if not out_of_range and asked and all(s is None for s in scored):
            out_of_range = [h for h in head if h in asked]  # M20 is there and 600# is there, but never in one row
        if out_of_range:
            out.append("NOTE: no row of this table covers the %s asked about. This table does not answer the question."
                       % " / ".join(out_of_range))
        several = [] if out_of_range else maybe
        if several:
            out.append(SEVERAL)
            out += ["- " + line(r) for r in several[:40]]
        others = [r for r in body if not any(r is x for x in several)]
        out.append("Other rows of the same table (do not use them for this question):" if several else "Table, one row per line:")
        shown = others[:max_other if several else 40]
        out += ["- " + line(r) for r in shown]
        if len(others) > len(shown):
            out.append("- (%d more rows not shown)" % (len(others) - len(shown)))
    return "\n".join(out), values


def arithmetic_help(texts, values):
    """Does the sums for percent rules found in the sources, for the model to use if the rule applies."""
    lines = []
    fmt = lambda x: ("%.3f" % x).rstrip("0").rstrip(".")
    sentences = re.split(r"(?<=[.;])\s+", re.sub(r"\s+", " ", " ".join(texts)))
    for v in sorted(set(values))[:4]:
        for sent in sentences:
            rule = 'Rule "%s"' % sent.strip()[:170]
            for word, pct in re.findall(r"(reduc|increas)\w*\s+by\s+(%s)\s*(?:percent|%%)" % NUM, sent, re.I):
                sign = -1 if word.lower() == "reduc" else 1
                lines.append("%s -> %s %s by %s percent = %s" % (rule, fmt(v), "reduced" if sign < 0 else "increased", pct,
                                                                 fmt(v * (1 + sign * float(pct) / 100))))
            for pct in re.findall(r"(%s)\s*(?:percent|%%)\s+of\s+the\s+(?:tabulated|table|listed)" % NUM, sent, re.I):
                lines.append("%s -> %s percent of %s = %s" % (rule, pct, fmt(v), fmt(v * float(pct) / 100)))
    lines = list(dict.fromkeys(lines))[:8]
    if not lines:
        return ""
    return ("ARITHMETIC HELP (already calculated). Use a line ONLY if the question describes the situation in "
            "that rule; if the question does not mention it, ignore the line:\n" + "\n".join("- " + l for l in lines))


_COMMON = set("""a an and are as at be been by can could do does did for from had has have how i if in into is it its
me my of on or our shall should that the their them then there these this those to us was we were what when where which
who whom whose why will with would you your about above across after against all also any applies apply applied around
before below between both but during each either every give given gives kind long many maximum minimum max min more most
much must need needed needs no not often only other over per please required requires require same show some such tell
than through type under until up use used using value values very while within without smaller larger bigger ones one
inch they them specification explain explains say says said standard standards document documents spec recommend
recommended correct right allowed permitted big small large high low best good proper properly exactly actually
company according per case cases thing things way get make made take put kindly sir tamil english evlo venum
irukkanum irukku irundha vekkanum ku la enna yenna epdi eppadi pannanum ethana""".split())
_QUANTITY = set("""thickness pressure temperature span torque speed diameter length width height weight load stress
velocity flow rating size grade clearance spacing distance slope allowance tolerance time depth capacity power voltage
current frequency density viscosity hardness strength factor ratio""".split())


def _stem(w):
    for suf in ("ations", "ation", "ings", "ing", "ment", "ies", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[:-len(suf)]
            break
    return w[:6]


def missing_terms(question, chunk_texts):
    """What the question asks about that the sources never mention: single words, and "<thing> <quantity>"
    pairs that never share a passage. "Wall thickness" is not covered just because one passage says
    "ring wall" and another says "insulation thickness"."""
    texts = [expand(t).lower() for t in chunk_texts]
    raw = re.findall(r"[a-z][a-z-]{2,}", question.lower())
    seen = lambda w: {i for i, t in enumerate(texts) if _stem(w) in t}
    out = [w for w in dict.fromkeys(raw) if w not in _COMMON and not seen(w)]
    for a, b in zip(raw, raw[1:]):  # words that are directly next to each other in the question
        if b in _QUANTITY and a not in _COMMON and a not in _QUANTITY and not seen(a) & seen(b) and a + " " + b not in out:
            out = [w for w in out if w != a] + [a + " " + b]
    return out


def not_covered(question, missing):
    """True only when code can be confident the library does not cover the question: a refusal written
    by code is a hard stop, so a doubtful case is left to the model instead."""
    if any(" " in m for m in missing):
        return True
    # "Which gasket type ...", "What valve ...": the very thing asked for is mentioned nowhere.
    thing = re.search(r"\b(?:which|what)\s+(?:type\s+of\s+|kind\s+of\s+|grade\s+of\s+)?([a-z][a-z-]{2,})", question.lower())
    if thing and thing.group(1) in missing:
        return True
    words = re.findall(r"[a-z][a-z-]{2,}", question.lower())
    # "design pressure of a pig launcher": a quantity is asked for a two-word thing the library never names.
    if any(w in _QUANTITY for w in words) and any(a in missing and b in missing for a, b in zip(words, words[1:])):
        return True
    content = {w for w in re.findall(r"[a-z][a-z-]{2,}", question.lower()) if w not in _COMMON}
    return len(missing) >= 3 and len(missing) >= 0.6 * max(1, len(content))


def tidy(answer):
    """Small models sometimes tack the refusal sentence onto a real answer; a real answer wins."""
    a = re.sub(r"\n+\s*(Source|Sources)\s*:\s*(?=\[)", " ", answer).strip()
    stripped = re.sub(r"(?:(?<=[.!?\]])|^)\s*The documents do not cover this( question)?( directly)?\.?\s*$", "", a, flags=re.I).strip()
    return stripped if len(stripped) > 25 and stripped[-1] in ".!?])" else a


def _numbers(text):
    """Numbers as written, sign and thousands separators understood: {-29.0, 1500.0, ...} with their decimals."""
    out = []
    for m in _NUMBER.finditer(text):
        if m.group(0).startswith("-") and re.search(r"[\d)]\s*$", text[:m.start()]):
            raw = m.group(0)[1:]
        else:
            raw = m.group(0)
        clean = re.sub(r"minus\s+", "-", raw.lower()).replace(",", "")
        out.append((float(clean), len(clean.split(".")[1]) if "." in clean else 0, raw))
    return out


def unverified_numbers(answer, source_text):
    """Numbers in the answer that appear nowhere in the sources, the question or the arithmetic help.
    This proves a number was not invented; it cannot prove it was taken from the right place."""
    body = re.sub(r"\[\d{1,2}(?:\s*,\s*\d{1,2})*\]", " ", answer)          # citations
    body = re.sub(r"(?m)^\s*\d+[.)]\s", " ", body)                           # list numbering
    known = [v for v, _, _ in _numbers(source_text)]
    worked_out = [_num(x) for x in re.findall(r"percent(?: of %s)? = (%s)" % (NUM, NUM), source_text)]
    # "reduce by 25 percent" legitimately brings 0.75 and 75 into a shown calculation.
    for pct in re.findall(r"(%s)\s*(?:percent|%%)" % NUM, source_text):
        known += [float(pct) / 100, 1 - float(pct) / 100, 1 + float(pct) / 100, 100 - float(pct), 100 + float(pct)]
    bad = []
    for v, decimals, raw in _numbers(body):
        exact = any(abs(k - v) < 1e-9 for k in known)
        # Only a calculated value may be rounded for display (3.225 -> 3.23), never to a whole number. A value printed
        # in a document is copied as it stands: a tolerance of 0.41 is not 0.4.
        rounded = decimals >= 1 and any(abs(round(k, decimals) - v) < 1e-9 for k in worked_out)
        if not exact and not rounded and raw not in bad:
            bad.append(raw)
    return bad


def other_row_numbers(answer, source_text):
    """Numbers the answer took from a table row the matcher ruled out for this question.

    A wrong row passes unverified_numbers, because its value is in the sources. Seen on a real PC: the
    matcher picked "Up to 15 | 24 h", a second, half-read copy of the table showed only "Above 15 | 48 h",
    and the model answered 48 h with a green stamp. A value that sits in a ruled-out row and not in the
    matched row is flagged; a false flag costs a look at the page, a missed one is a wrong number."""
    matched, ruled_out, mode = set(), set(), None
    lines = source_text.rstrip().splitlines()
    if lines and not lines[-1].startswith("- "):  # the grounding text ends with the question: its numbers are the user's
        matched |= {abs(v) for v, _, _ in _numbers(lines[-1])}
    for ln in lines:
        s = ln.strip()
        if s in ("Row that matches the question:", SEVERAL):
            mode = "match"
        elif s.startswith("Other rows of the same table"):
            mode = "other"
        elif s.startswith("NOTE: no row of this table covers"):
            mode = "note"  # the matcher already said this table does not answer the question: all its rows are ruled out
        elif s == "Table, one row per line:" and mode == "note":
            mode = "other"
        elif s.startswith("Value that answers the question:"):
            matched |= {abs(v) for v, _, _ in _numbers(s)}
        elif s.startswith('- Rule "'):
            matched |= {abs(v) for v, _, _ in _numbers(s)}
        elif mode in ("match", "other") and s.startswith("- "):
            (matched if mode == "match" else ruled_out).update(abs(v) for v, _, _ in _numbers(s))
        else:
            mode = None
    body = re.sub(r"\[\d{1,2}(?:\s*,\s*\d{1,2})*\]", " ", answer)
    body = re.sub(r"(?m)^\s*\d+[.)]\s", " ", body)
    bad = []
    for v, _, raw in _numbers(body):
        if abs(v) in ruled_out and abs(v) not in matched and raw not in bad:  # "±0.8" and "-0.8" are one value here
            bad.append(raw)
    return bad


TANGLISH_SYSTEM = (
    "Rewrite the English answer in Tanglish: spoken Tamil written in English letters, mixed with English "
    "technical words, the way Tamil engineers talk at work. Keep every number, unit, grade, document name "
    "and [1]-style citation exactly as given. Do not add, remove or change any fact. Reply with the Tanglish text only.")
TANGLISH_SHOTS = [
    ("The hold time for a tank above 15 m diameter is 48 hours [1].",
     "15 m diameter ku mela irukkura tank ku hold time 48 hours [1]."),
    ("The torque for M16 bolts on a 150# flange is 110 Nm [1]. Use molybdenum disulphide lubricant [1].",
     "150# flange la M16 bolts ku torque 110 Nm kudukkanum [1]. Lubricant ah molybdenum disulphide use pannanum [1]."),
    ("Carbon steel piping below 120 degrees C needs a total dry film thickness of 250 microns [1]. "
     "Surface preparation must be Sa 2.5 [1].",
     "120 degrees C ku keezha irukkura carbon steel piping ku total dry film thickness 250 microns venum [1]. "
     "Surface preparation Sa 2.5 la irukkanum [1]."),
    ("The documents do not cover this.", "Indha vishayam namma documents la illa."),
]


def tanglish_request(english):
    msgs = []
    for en, ta in TANGLISH_SHOTS:
        msgs += [{"role": "user", "content": en}, {"role": "assistant", "content": ta}]
    return {"system": TANGLISH_SYSTEM, "messages": msgs + [{"role": "user", "content": english}], "max_tokens": 500}


def _value_units(text):
    """{(value, unit word after it)}: "15 m ... 48 hours" must not come back as "48 m ... 15 hours"."""
    text = re.sub(r"\[\d{1,2}(?:\s*,\s*\d{1,2})*\]", " ", text)
    out = set()
    for m in _NUMBER.finditer(text):
        nxt = re.match(r"\s*([a-zA-Z#°%]+)", text[m.end():])
        out.add((_num(m.group(0)) if not re.search(r"[\d)]\s*$", text[:m.start()]) else abs(_num(m.group(0))),
                 _unit(nxt.group(1)) if nxt else ""))
    return out


def tanglish_ok(english, tanglish):
    """The reworded answer must carry exactly the same values with the same units, keep its meaning, and be Tanglish."""
    values = lambda t: {v for v, _ in _value_units(t)}
    if values(english) != values(tanglish):
        return False
    # Units are kept in English in Tanglish, so each value must still sit next to its own unit.
    en_units = {(v, u) for v, u in _value_units(english) if u in _UNITS.values() or len(u) <= 3}
    ta = _value_units(tanglish)
    if any(u and (v, u) not in ta and any(tv == v and tu in {eu for _, eu in en_units} - {u} for tv, tu in ta) for v, u in en_units):
        return False
    tamil = re.search(r"\b(ku|la|irukk\w*|venum|pannanum|kudukk?anum|illa|mela|keezha|indha|andha|dhaan|aagum|thaan)\b", tanglish, re.I)
    # "illa" negates a sentence: reject it unless the English answer is itself a negative; and a "not" must not vanish.
    neg_en = bool(re.search(r"\b(not|no|never|without|cannot)\b", english, re.I))
    neg_ta = bool(re.search(r"\b(illai?|kudathu|koodathu|matt\w*|vendam)\b", tanglish, re.I))
    return bool(tamil) and len(tanglish) > 10 and neg_en == neg_ta


# ---------- which column and table a value belongs to ----------
def _canon(text):
    """Lower case, with every way of writing the same thing turned into one ("wall thickness" -> "wt")."""
    low = " " + re.sub(r"[^a-z0-9&#½¼¾⅛⅜⅝⅞.-]+", " ", text.lower()) + " "
    for group in ALIASES:
        to = group[1] if group[0] in ("cs", "ss", "las") else group[0]
        for a in sorted(group, key=len, reverse=True):
            if a != to:
                low = low.replace(" %s " % a, " %s " % to)
    return low


def _word(w):
    return _stem(w).rstrip("e")  # valve, valves -> valv


_SIDES = {"low", "high"}


_ASKED_AS = {"wide": "width", "thick": "thickness", "heavy": "weight", "deep": "depth", "tall": "height"}


def _content(text, ignore=_COMMON - _SIDES):
    text = re.sub(r"(?i)\bhow (wide|thick|heavy|deep|tall)\b", lambda m: _ASKED_AS[m.group(1).lower()], text)
    text = re.sub(r"(?i)\b(long|short)[ -]radius\b", lambda m: m.group(1) + "radius radius", text)
    return {_word(w) for w in re.findall(r"[a-z][a-z-]*[a-z]", re.sub(r"\bnon-", "un", _canon(text))) if w not in ignore}


def _cells(block):
    """[(column header, value)] of the labelled rows in one source block of the prompt."""
    return [tuple(cell.split(": ", 1)) for ln in block.splitlines() if ln.startswith("- ")
            for cell in ln[2:].split("; ") if ": " in cell]


_KINDS = {_word(w) for w in (_QUANTITY | _SIDES) - {"size", "grade", "rating", "spacing"}} | {"od", "id", "wt"}


def _fit(asked, words):
    """Words that were asked for, less two when the column is about a quantity nobody asked for (a tolerance)."""
    return len(asked & words) - 2 * bool((words & _KINDS) - asked)


def _title(head_line):
    """The table's own heading out of "[1] document - Page 13 (table) - heading"."""
    return head_line.rsplit(" - ", 1)[-1] if head_line.count(" - ") >= 2 else ""


def table_fit(question, heading, headers):
    """How well the best column of a table fits what is asked ("wall thickness", "stainless steel")."""
    asked, title = _content(question), _content(_title(heading))
    return max([_fit(asked, title | _content(h)) for h in headers], default=0)


_CODE = re.compile(r"\b[A-Z]{1,4}\d+[A-Za-z]?\b")  # grades and sizes: A333, TP304, M24


def _source_blocks(source_text):
    """The numbered sources. "Table 5 (continued)" gets the name of the table it continues."""
    blocks = _numbered(source_text)
    names = [_title(b.split("\n", 1)[0]) for b in blocks]
    for i, name in enumerate(names):
        m = re.match(r"(?i)\s*(table\s+[\w.-]+).*\bcont(?:inued|'?d|\.)", name)
        whole = m and next((n for n in names if n.lower().startswith(m.group(1).lower()) and not re.search(r"(?i)\bcont", n)), "")
        if whole:
            head, _, rest = blocks[i].partition("\n")
            blocks[i] = head[:len(head) - len(name)] + whole + "\n" + rest
    return blocks


def _numbered(source_text):
    return [b for b in re.split(r"\n\n(?=\[\d+\] |ARITHMETIC HELP)", source_text) if re.match(r"\[\d+\] ", b)]


def _answer_body(answer):
    return re.sub(r"(?m)^\s*\d+[.)]\s", " ", re.sub(r"\[\d{1,2}(?:\s*,\s*\d{1,2})*\]", " ", answer))


def _codes(text):
    """Standards and grades by name, the metric M aside: "a106" asks for the "ASTM A106M" column."""
    return {re.sub(r"(?<=\d)m$", "", c.lower()) for c in _CODE.findall(text.upper())}


def wrong_column_numbers(answer, source_text, question):
    """Numbers that stand only in a column (or table) which fits the question less well than a competing one:
    the stainless tolerance given for carbon steel, the diameter tolerance given for wall thickness."""
    asked, spots, prose = _content(question) | _codes(question), [], []
    said_by = _tokens(_frac(question)), _query_numbers(_frac(question))
    for b in _source_blocks(source_text):
        head, _, rest = b.partition("\n")
        cells = _cells(rest)
        if not cells:
            prose.append(rest)
            continue
        for h, v in cells:
            nums = {abs(x) for x, _, _ in _numbers(_frac(v))} | {c.lower() for c in _CODE.findall(v)}
            if nums:
                spots.append((head, _content(_title(head)), h, _content(h) | _codes(h), nums, _cell_match(v, h, *said_by) != 0))
    free = {abs(v) for v, _, _ in _numbers(_frac(question + "\n" + "\n".join(prose)))}
    if "ARITHMETIC HELP" in source_text:
        free |= {abs(v) for v, _, _ in _numbers(source_text.split("ARITHMETIC HELP", 1)[1])}
    free |= {c.lower() for c in _CODE.findall(question + "\n" + "\n".join(prose))}
    fit = lambda s: _fit(asked, s[1] | s[3])
    # "for schedule 40", "on class 300" say which row is meant; they are not the value given.
    body = re.sub(r"(?i)\b(?:sch(?:edule)?|class)\.?\s*\d+s?\b|\b\d{3,4}\s?#", " ", _answer_body(answer))
    bad = []
    # The text excuses a value only in the same unit: "1 mm per meter" says nothing about a tolerance of 1 %.
    said, mine = {}, {abs(v) for v, _, _ in _numbers(_frac(question))}
    for v, u in _measured("\n".join(prose)):
        said.setdefault(v, set()).add(u)
    free -= {v for v, u in _measured(body) if u and v not in mine and u not in said.get(v, set())
             and any(v in s[4] for s in spots)}
    for v, raw in [(abs(v), raw) for v, _, raw in _numbers(_frac(body))] + [(c.lower(), c) for c in _CODE.findall(body)]:
        own = [s for s in spots if v in s[4]]
        if not own or v in free or raw in bad:
            continue
        best = max(map(fit, own))
        for o in spots:
            if fit(o) <= best or o[5]:  # the column a row is chosen by (the pipe size) is not a rival
                continue
            # Columns compete when they hold the same kind of thing: "hold time" does not compete with "settlement points".
            if any((s[3] & o[3]) if s[0] == o[0] else ((s[1] | s[3]) & (o[1] | o[3])) for s in own):
                bad.append(raw)
                break
    return bad


def _listed(text):
    """{code: kind} of the standards and grades in a cell; codes of one kind (A53, A106, API 5L) are alternatives."""
    up = text.upper()
    out = {re.sub(r"\s", "", c).lower(): "standard" for c in re.findall(r"\bAPI\s?\d+[A-Z]*\b", up)}
    for c in _codes(text):
        kind = re.match(r"[a-z]+", c).group(0)
        if kind != "api":
            out[c] = "standard" if kind == "a" else kind
    return out


def some_of_several(answer, source_text, question):
    """What the answer names as THE answer although the sources list others beside it: one standard out of a cell that
    lists three, or the value of one row when several rows fit and the question does not say which."""
    blocks, body, bad = _source_blocks(source_text), _answer_body(answer), []
    values = [v for b in blocks for _, v in _cells(b)]
    given, named = _listed(body), _listed(question)
    for code, kind in given.items():
        homes = [cell for cell in map(_listed, values) if code in cell]
        left_out = [{c for c, k in cell.items() if k == kind} - set(given) for cell in homes]
        if homes and all(left_out) and not any(set(cell) & set(named) for cell in homes):
            bad.append(code.upper())
    mine = {abs(v) for v, _, _ in _numbers(_frac(question))}
    said = {abs(v) for v, _, _ in _numbers(_frac(body))}
    for b in blocks:
        if SEVERAL not in b:
            continue
        rows = [dict(_cells(ln)) for ln in b.split(SEVERAL, 1)[1].split("\nOther rows", 1)[0].splitlines() if ln.startswith("- ")]
        for h in {h for r in rows for h in r}:
            cells = [{abs(v) for v, _, _ in _numbers(_frac(r.get(h, "")))} for r in rows]
            taken = said & set().union(*cells) - set.intersection(*cells) - mine
            if taken and not set().union(*cells) <= said | mine:
                bad += ["%g" % v for v in sorted(taken) if "%g" % v not in bad]
    return bad


def _sides(text):
    low = re.sub(r"\d\s*min\b|\(\s*min\s*\)", " ", text.lower())
    also = {"max": "highest|greatest|largest", "min": "lowest|smallest|least(?<!at least)"}
    return {("side", k) for k in ("max", "min") if re.search(r"\b(?:%s(?:imum)?|%s)\b" % (k, also[k]), low)} | _marks(text)


def _other_side(said, source_text, question, mine):
    """The minimum given for the maximum, or the class 150 column for class 300."""
    asked, bad = _sides(question), []
    for b in _source_blocks(source_text):
        if "Row that matches the question:\n- " not in b:
            continue
        row, right, wrong = _cells(b.split("Row that matches the question:\n", 1)[1].split("\n", 1)[0]), set(), set()
        for h, c in row:
            have, nums = _sides(h), {abs(v) for v, _, _ in _numbers(_frac(c))}
            against = any(k == a and v != w for k, v in have for a, w in asked) and not have & asked
            (wrong if against else right if have & asked else set()).update(nums)
        if not right & set(said):
            bad += [said[v] for v in sorted(wrong - right - mine) if v in said and said[v] not in bad]
    return bad


def two_documents(answer, source_text, question):
    """The same table in two documents (or two revisions) with different values, and the answer gives only one."""
    said, seen, bad = {abs(v): raw for v, _, raw in _numbers(_frac(_answer_body(answer)))}, [], []
    name = lambda h: frozenset(_content(h)) | frozenset(_sides(h))
    for b in _source_blocks(source_text):
        if "Row that matches the question:\n- " in b:
            head = b.split("\n", 1)[0]
            row = _cells(b.split("Row that matches the question:\n", 1)[1].split("\n", 1)[0])
            seen.append((head, frozenset(_content(re.sub(r"(?i)\(?\bcont(?:inued|d|\.)?\)?", " ", _title(head)))), {name(h): {abs(v) for v, _, _ in _numbers(_frac(c))} for h, c in row}))
    for i, (head, title, one) in enumerate(seen):
        for head2, title2, two in seen[i + 1:]:
            own, own2 = _content(head) - _content(head2), _content(head2) - _content(head)
            named = [bool(_content(question) & own), bool(_content(question) & own2)]
            if title == title2 and named[0] != named[1]:
                right, wrong = (one, two) if named[0] else (two, one)
                for h in set(one) & set(two):
                    bad += [said[v] for v in wrong[h] - right[h] if v in said and said[v] not in bad and v not in _asked_numbers(question)]
            if title != title2 or any(named):
                continue  # other tables, or the question names one of the documents (the GRP standard)
            for h in set(one) & set(two):
                both = one[h] | two[h]
                if one[h] != two[h] and both & set(said) and not both <= set(said):
                    bad += [said[v] for v in both if v in said and said[v] not in bad]
    return bad


def _plain(header):
    """The words of a header without its units: "Bend radius (mm)" -> bend, radius."""
    return {w for w in _content(re.sub(r"\(.*?\)", " ", header)) | (_content(header) & _KINDS) if w not in _MEASURES and w not in ("column", "deg")} | _codes(header)


def _columns(row, question, asked):
    """{column: how well it fits what is asked}, for the columns of a row that hold a value and did not choose the row.
    A header that covers a number of the question ("Stress at 200 C", "80" under schedule) counts most."""
    words, tokens_, nums = _content(question) | _codes(question), _tokens(_frac(question)), _query_numbers(_frac(question))
    heads = {h: {q for q in asked if _covers(h, q)} for h, _ in row}
    out = {}
    for h, c in row:
        if not re.search(r"\d", c) or _cell_match(c, h, tokens_, nums):
            continue
        out[h] = _fit(words, _plain(h)) + 5 * bool(heads[h]) + 5 * bool(_sides(h) & _sides(question))
    return out


def _covers(cell, v):
    if re.fullmatch(r"(?i)all|any", cell.strip()) or any(abs(_num(x) - v) < 1e-9 for x in re.findall(NUM, _frac(cell))):
        return True
    inner = re.sub(r"\s*\(.*?\)\s*$", "", cell)
    test = _range(cell)[0] or _range(re.split(r"\s+[-\u2013\u2014]\s+(?=\D)|,\s", cell)[0])[0] or _range(inner)[0]
    return bool(test) and (test(v) or bool(re.search(r"(?:^|\s)(?:-|minus )\d", signs(cell))) and test(-v))


def mixed_up(answer, source_text, question):
    """Two sizes asked for in one question: which value belongs to which cannot be checked from the numbers alone,
    so every value must stand nearer to its own size than to the other."""
    items = list(dict.fromkeys(m.group(0).strip().lower() for m in _ITEM.finditer(signs(question))))
    pairs = [(a, b) for i, a in enumerate(items) for b in items[i + 1:] if _shape(a) == _shape(b)]
    if not pairs or re.search(r"(?i)\bbetween\b", question):
        return []
    body, bad = _frac(_answer_body(answer)).lower(), []
    key = lambda item: (_frac(item).lower(), [abs(_num(x)) for x in re.findall(NUM, _frac(item))])
    rows = [r for b in _source_blocks(source_text) for r in (_cells(ln) for ln in b.splitlines() if ln.startswith("- ")) if r]
    owns = lambda r, it: any(it == _frac(c).lower() or (re.fullmatch(NUM, _frac(c)) and re.match(NUM, it) and _num(c) == key(it)[1][0]) for _, c in r[:1])
    for a, b in pairs:
        a, b = key(a)[0], key(b)[0]
        for part in re.split(r"[;,\n]|\band\b|\.\s", body):
            for one, two in ((a, b), (b, a)):
                if one in part and two not in part:
                    mine = {abs(_num(x)) for r in rows if owns(r, one) for _, c in r for x in re.findall(NUM, _frac(c))}
                    other = {abs(_num(x)) for r in rows if owns(r, two) for _, c in r for x in re.findall(NUM, _frac(c))}
                    bad += [raw for v, _, raw in _numbers(part) if abs(v) in other - mine]
    return bad


def wrong_place(answer, source_text, question):
    """Values that stand in the right row but not in the column asked for, or in one of two columns that fit equally."""
    asked = _asked_numbers(question)
    said = {abs(v): raw for v, _, raw in _numbers(_frac(_answer_body(answer)))}
    worked = {v for v, *_ in ((v, b) for _, v, b, _ in rules(source_text, question)) if any(abs(v - x) < 0.006 for x in said)}
    rows, prose = [], set()
    for b in _source_blocks(source_text):
        lines = [r for r in (_cells(ln) for ln in b.splitlines() if ln.startswith("- ")) if r]
        if not lines:
            prose |= {abs(v) for v, _, _ in _numbers(_frac(b))}
        if "Row that matches the question:\n- " in b:
            lines = [_cells(b.split("Row that matches the question:\n", 1)[1].split("\n", 1)[0])]
        elif SEVERAL in b or "NOTE: no row" in b:
            continue
        rows += [r for r in lines if all(any(_covers(c, q) or _covers(h, q) for h, c in r) for q in asked)]
    if worked or not said:
        return []
    fine, bad = set(), []
    for r in rows:
        fit, vals = _columns(r, question, asked), {h: {abs(_num(x)) for x in re.findall(NUM, _frac(c))} for h, c in r}
        top = max(fit.values(), default=0)
        if top <= 0:
            continue
        best = [h for h in fit if fit[h] == top]
        given = [h for h in best if vals[h] & set(said)]
        twins = [h for h in best if given and h not in given and _plain(h) == _plain(given[0])
                 and _column_measures(h, []) == _column_measures(given[0], []) and vals[h] != vals[given[0]]]
        if given and not twins:
            fine |= set(said)
        elif twins or len({frozenset(_plain(h)) for h in best}) == 1:
            inside = set().union(*vals.values())
            if not (set(said) - asked) & prose:
                bad += [said[v] for v in said if v in inside and said[v] not in bad]
    return [] if fine else bad


def wrong_passage(answer, source_text, question):
    """A value from a sentence about something else, when another sentence with a value of the same kind says more of
    what was asked: 30 minutes for lines above ground, asked about buried lines (24 hours)."""
    words, body = _content(question) | _codes(question), _answer_body(answer)
    said, tables = {(v, u) for v, u in _measured(body) if u}, set()
    spots = []
    for b in _source_blocks(source_text):
        if any(ln.startswith("- ") for ln in b.splitlines()):
            tables |= {abs(v) for v, _, _ in _numbers(_frac(b))}
            continue
        title = _content(_title(b.split("\n", 1)[0]))
        for part in re.split(r"(?<=[.;])\s+|\n+", b.partition("\n")[2]):
            spots.append((_content(part), title, {(v, u) for v, u in _measured(part) if u}))
    out = []
    for v, u in said:
        kind = next((k for k in _ALIKE if u in k), {u})
        homes = [s for s in spots if (v, u) in s[2]]
        if not homes or v in tables or v in _asked_numbers(question):
            continue
        best = max(len(words & s[0]) for s in homes)
        for w, _, vals in spots:
            rival = {x for x in vals if x[1] in kind}
            if rival and not rival & said and len(words & w) > best and all((w & words) - s[0] and s[0] - w - words for s in homes):
                out.append("%g" % v)
                break
    return out


def _asked_numbers(question):
    plain = re.sub(r"(?i)\b(?:api|asme|astm|iso|en|is|bs|din|ansi|awwa|nace|section|clause|table|figure|appendix|para|rev|revision)\.?\s*[a-z]?\d[\d.]*", " ", question)
    # "2 lines of 6 inch pipe": a count, not something a table is chosen by.
    plain = re.sub(r"(?i)\b\d+\s+(?:nos?\.?|lines|pipes|pieces|flanges|spools|supports|joints|tanks|bolts|coats|times)\b(?!\s*(?:size|class))", " ", plain)
    return {abs(v) for v, _, _ in _numbers(_frac(plain))}


def unplaced(answer, source_text, question):
    """Values from a table row that does not account for every number in the question. Whatever the reason the matcher
    did not see it (a heading it does not know, a unit written another way), a row that says nothing about the class 300
    or the 150 C that was asked for cannot be the answer."""
    asked = _asked_numbers(question)
    if not asked:
        return []
    rows, prose, sums = [], set(), {}
    for b in _source_blocks(source_text):
        lines = [_cells(ln) for ln in b.splitlines() if ln.startswith("- ")]
        lines = [r for r in lines if r]
        if not lines:
            prose |= {abs(v) for v, _, _ in _numbers(_frac(b))}
        inside = {_num(x) for r in lines for _, c in r for x in re.findall(NUM, _frac(c))}
        several = b.split(SEVERAL, 1)[1].split("\nOther rows", 1)[0] if SEVERAL in b else ""
        chosen = [_cells(ln) for ln in several.splitlines() if ln.startswith("- ")]  # an open-ended question reached these
        rows += [(r, None if r in chosen else inside) for r in lines]
    for _, value, base, _ in rules(source_text, question):
        sums.setdefault(value, set()).add(base)

    bad = []
    for v, _, raw in _numbers(_frac(_answer_body(answer))):
        v = abs(v)
        if v in asked or v in prose or raw in bad:
            continue
        want = {v} | sums.get(v, set())
        homes = [(r, inside) for r, inside in rows if any(_num(x) in want for _, c in r for x in re.findall(NUM, _frac(c)))]
        if homes and not any(inside is None or all(any(_covers(c, q) or _covers(h, q) for h, c in r) or (q in prose and q not in inside) for q in asked)
                             for r, inside in homes):
            bad.append(raw)
    return bad


def excluded(source_text, question):
    """What the question rules out ("all services except water"): the row matcher picks rows by what they are, not by
    what they are not, so such an answer cannot be checked."""
    m = re.search(r"\b(?:except(?:ing)?|excluding|other than|apart from|besides)\b.*", question, re.I)
    if m:
        return m.group(0)
    for w in re.findall(r"\bun([a-z]{5,})\b", question.lower()):  # "uninsulated", when the table says "insulated"
        cells = " ".join(v.lower() for b in _source_blocks(source_text) for _, v in _cells(b))
        if re.search(r"\b%s\b" % w, cells) and (not re.search(r"\b(?:un|not |non-?)%s\b" % w, cells) or not re.search(r"Row that matches[^\n]*\n[^\n]*\b(?:un|not |non-?)%s\b" % w, source_text.lower().replace("row that", "Row that"))):
            return "un" + w
    for m in re.finditer(r"\b(?:not|non|no|without)[ -]+(?:for |an? |the )?([a-z]{4,})", question.lower()):
        for b in _source_blocks(source_text):
            if "Row that matches the question:\n- " in b:
                row = b.split("Row that matches the question:\n", 1)[1].split("\n", 1)[0]
                if any(re.search(r"\b%s\b" % m.group(1), v.lower()) and not re.search(r"\b(?:not|non)\b", v.lower()) for _, v in _cells(row)):
                    return m.group(0)
    return ""


def wrong_cell(answer, source_text, question):
    """Numbers taken from the right row but from a column the question does not mention, while the column it does
    mention is left out: the settlement points (16) given as the hold time (48)."""
    asked, bad = _content(question) | _codes(question), []
    said = {abs(v): raw for v, _, raw in _numbers(_frac(_answer_body(answer)))}
    mine = {abs(v) for v, _, _ in _numbers(_frac(question))}
    rows, elsewhere = [], set(mine)
    for b in _source_blocks(source_text):
        if "Row that matches the question:\n- " not in b:
            elsewhere |= {abs(v) for v, _, _ in _numbers(_frac(b.split("\n", 1)[-1]))}
            continue
        row = _cells(b.split("Row that matches the question:\n", 1)[1].split("\n", 1)[0])
        chosen_by = lambda h, c: _cell_match(c, h, _tokens(_frac(question)), _query_numbers(_frac(question)))
        rows.append([(_content(h) | _codes(h), {abs(v) for v, _, _ in _numbers(_frac(c))}) for h, c in row if not chosen_by(h, c)])
    if "ARITHMETIC HELP" in source_text:
        elsewhere |= {abs(v) for v, _, _ in _numbers(source_text.split("ARITHMETIC HELP", 1)[1])}
    bad += _other_side(said, source_text, question, mine)
    for row in rows:
        fits = [(_fit(asked, words), nums) for words, nums in row]
        top = max((f for f, _ in fits), default=0)
        best = [nums for f, nums in fits if f == top > 0 and nums - mine]
        if len(best) != 1 or best[0] & set(said):
            continue  # no single column is asked for, or its value is in the answer
        bad += [said[v] for f, nums in fits if f <= 0 for v in nums if v in said and v not in elsewhere and said[v] not in bad]
    return bad


_LIMITS = {_word(w) for w in "above below over under up to than less more greater from between and or not no".split()}


def wrong_words(answer, source_text, question):
    """Words that stand only in rows ruled out for this question (the lubricant of another bolt), and a yes or no
    ("not required") that is the opposite of the matching row's."""
    words = lambda t: {_word(w) for w in re.findall(r"[a-z]{4,}", _canon(t))} - _LIMITS
    body = re.sub(r"n['\u2019]t\b", " not", _answer_body(answer).lower())
    matched, other, free, bad = [], [], words(question), []
    codes = _codes(question)
    for b in _source_blocks(source_text):
        head, _, rest = b.partition("\n")
        free |= words(head)
        codes |= _codes(head)
        chosen, _, ruled = rest.partition("\nOther rows of the same table")
        if rest.startswith("NOTE: no row of this table covers"):
            other += _cells(rest)
            continue
        if not re.match(r"Row that matches|Rows that fit", chosen):
            free |= words(rest)
            codes |= _codes(rest)
            continue
        matched += _cells(chosen)
        if chosen.startswith(SEVERAL):  # the coating of one schedule, when the question does not say which schedule
            rows = [dict(_cells(ln)) for ln in chosen.splitlines() if ln.startswith("- ")]
            for h in {h for r in rows for h in r}:
                cells = [words(r.get(h, "")) - words(question) for r in rows]
                every, said = set().union(*cells), words(body)
                if said & every - set.intersection(*cells) and any(c and not c & said for c in cells):
                    bad += sorted(said & every)
        other += _cells(ruled)
    free |= {w for h, v in matched for w in words(h + " " + v)} | {w for h, _ in other for w in words(h)}
    bad += sorted(({w for _, v in other for w in words(v)} - free) & words(body))
    codes |= {c for h, v in matched for c in _codes(h + " " + v)} | {c for h, _ in other for c in _codes(h)}
    bad += sorted(c.upper() for c in ({c for _, v in other for c in _codes(v)} - codes) & _codes(_answer_body(answer)))
    negated = lambda t, w: re.search(r"\b(?:not|no)\s+(?:\w+\s+)?%s" % re.escape(w), t.lower())
    for h, v in matched:
        for w in re.findall(r"[a-z]{6,}", v.lower()):
            pair = [x for k, x in other if k == h and w in x.lower() and bool(negated(x, w)) != bool(negated(v, w))]
            stem = w[:-1] if w.endswith("ed") else w
            if pair and re.search(r"\b" + re.escape(stem), body) and bool(negated(body, stem)) != bool(negated(v, w)):
                bad.append(w)
    return list(dict.fromkeys(bad))


_TENS = {w: 10 * i for i, w in enumerate("ten twenty thirty forty fifty sixty seventy eighty ninety".split(), 1)}
_ONES = {w: i for i, w in enumerate("""one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen""".split(), 1)}


def spelled(text):
    """"twenty-four hours" -> "24 hours", so a number in words is checked like any other. Small counts ("two supports",
    "one of") stay words unless a unit follows."""
    def one(m):
        v = _TENS[m.group(1).lower()] + (_ONES[m.group(2).lower()] if m.group(2) else 0) if m.group(1) else _ONES[m.group(3).lower()]
        if m.group(4):
            v *= 100
        return str(v) if v >= 11 or _measure(m.group(5)) else m.group(0)
    small = "|".join(list(_ONES)[:9])
    return re.sub(r"\b(?:(%s)(?:[- ](%s))?|(%s))( hundred)?\b(?=\s*([a-zA-Z%%]*))" % ("|".join(list(_TENS)[1:]), small, "|".join(sorted(_ONES, key=len, reverse=True))),
                  one, text, flags=re.I)


def rules(source_text, question):
    """[(rule sentence, calculated value, base value, does its special condition stand in the question)]. "Reduce by 25
    percent where valves are present" applies only when the question speaks of a valve."""
    asked, out = _content(question), []
    for sent, base, value in re.findall(r'(?m)^- Rule "(.*)" -> (?:%s percent of )?(%s).*= (%s)$' % (NUM, NUM, NUM), source_text):
        key = sent[:60]
        home = next((b for b in _source_blocks(source_text) if key in re.sub(r"\s+", " ", b)), "")
        usual = set()
        for s in re.split(r"(?<=[.;])\s+", re.sub(r"\s+", " ", home)):
            if key not in s and not re.search(r"(?:percent|%)", s):
                usual |= _content(s)
        for b in _source_blocks(source_text):
            if any(abs(v) == float(base) for _, c in _cells(b) for v, _, _ in _numbers(_frac(c))):
                usual |= _content(" ".join([_title(b.split("\n", 1)[0])] + [h for h, _ in _cells(b)]))
        out.append((sent, float(value), float(base), bool(asked & (_content(sent) - usual))))
    return out


def applicable_help(sums, source_text, question):
    """The arithmetic lines whose condition is in the question: a model given the others uses them anyway."""
    yes = {sent for sent, _, _, applies in rules(source_text, question) if applies}
    lines = sums.strip().split("\n")
    keep = [ln for ln in lines[1:] if any(ln.startswith('- Rule "%s"' % s) for s in yes)]
    return "\n".join([lines[0]] + keep) if keep else ""


def misused_rules(answer, source_text, question):
    """Rules the answer left out although they apply, or used although their condition is not in the question."""
    given, found = {v for v, _, _ in _numbers(answer)}, rules(source_text, question)
    has = lambda v: any(abs(v - g) < 0.006 for g in given)
    must = {}
    for sent, value, _, applies in found:
        if applies:
            must.setdefault(sent, []).append(value)
    missed = [s for s, vals in must.items() if not any(map(has, vals))]
    plain = {v for b in _source_blocks(source_text) for v, _, _ in _numbers(b) if "Other rows" not in b}
    plain |= {v for _, v, _, applies in found if applies}
    wrongly = [s for s, v, _, applies in found if not applies and has(v) and v not in plain]
    return missed, wrongly


_MEASURES = {"mm", "m", "cm", "inch", "ft", "h", "min", "sec", "nm", "c", "f", "%", "micron", "bar", "psi", "kg", "kn", "mpa", "kpa", "ppm", "volt", "rpm", "times"}
_MORE_UNITS = {"volts": "volt", "percent": "%", "seconds": "sec", "second": "sec", "s": "sec", "minutes": "min", "feet": "ft", "foot": "ft"}


def _measure(word):
    w = word.lower().strip(".,;:()[]")
    u = _MORE_UNITS.get(w) or _unit(w)
    return u if u in _MEASURES and w != "in" else ""  # "in" is far more often the word than the unit


def _measured(text):
    """[(value, unit)] for every number with a word or sign after it; the unit is "" when that is not a unit."""
    return [(abs(_num(m.group(1))), _measure(m.group(2))) for m in
            re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*-?\s*(?:degrees\s+)?([a-zA-Z%°\"µ]+)", _frac(text))]


_UPPER = (r"(?:less|lower|smaller|shorter|fewer|lighter|thinner|narrower) than|below|under|up to|at most|within|exceed(?:s|ed|ing)?"
          r"|max(?:imum)?|upper limit|limited to|or less|or below|or under|or smaller|limit|allowable|permissible|tolerance|<|\u2264")
_LOWER = (r"(?:more|greater|higher|larger|bigger|longer|heavier|thicker|wider) than|above|over|at least|exceed(?:s|ed|ing)?|beyond"
          r"|min(?:imum)?|lower limit|or more|or above|or over|or greater|or larger|tolerance|>|\u2265")
_ABOUT = r"about|around|approx(?:imately|\.)?|roughly|nearly|almost|typically|usually|generally|normally|often|~"
_LINK = r"(?:\s+(?:or equal to|a|an|the|of|is|be))*\s*"


def vague(answer, source_text, question):
    """Exact values blurred by the model: "typically less than 48 hours" where the table says 48. A limit may be given
    only where the document (or the question) speaks of a limit in the same direction."""
    text, asked = bounds(_answer_body(answer)), bounds(question)
    # "not exceeding" became "up to"; an "exceeding" that is left means more than.
    upper, lower = _UPPER.replace(r"|exceed(?:s|ed|ing)?", ""), _LOWER
    mine = {abs(v) for v, _, _ in _numbers(_frac(question))}
    places = []  # (the words that go with it, its numbers)
    for b in _source_blocks(source_text):
        head, _, rest = b.partition("\n")
        places += [(_title(head) + " " + h + " " + v, v) for h, v in _cells(rest)]
        prose = "\n".join(ln for ln in rest.splitlines() if not ln.startswith("- "))
        places += [(s, s) for s in re.split(r"(?<=[.;])\s+|\n+", prose)]
    places = [(bounds(words), {abs(x) for x, _, _ in _numbers(_frac(v))}) for words, v in places]
    out = []
    for words, before, after in ((upper, r"(?:less|lower|smaller|shorter|fewer|lighter|thinner|narrower) than|below|under|up to|at most|max(?:imum)?|<|\u2264",
                                  r"or less|or below|or under|or smaller|max(?:imum)?|at most"),
                                 (lower, r"(?:more|greater|higher|larger|bigger|longer|heavier|thicker|wider) than|above|over|at least|exceeding|beyond|min(?:imum)?|>|\u2265",
                                  r"or more|or above|or over|or greater|or larger|min(?:imum)?|at least"),
                                 (_ABOUT, _ABOUT, r"or so|approximately|approx")):
        has = re.compile(r"(?i)(?<![a-z])(?:%s)(?![a-z])" % words)
        found = re.findall(r"(?i)(?<![a-z])(?:%s)%s(%s)(?![\d.]*\d)" % (before, _LINK, NUM), text)
        found += re.findall(r"(?i)(?<![\w.])(%s)\s*(?:[a-z%%\u00b0]+\s+){0,2}(?:%s)(?![a-z])" % (NUM, after), text)
        # "above 15 m" in a question says which row; only "maximum", "limit" and the like ask for a limit.
        if words != _ABOUT and re.search(r"(?i)\b(?:max|min|maximum|minimum|limits?|allowed|allowable|permissible|highest|lowest|at (?:most|least))\b", asked):
            continue
        for n in found:
            v = abs(_num(n))
            near = [w for w, nums in places if v in nums]
            if v not in mine and near and not any(has.search(w) or words != _ABOUT and re.search(r"(?i)\b(?:not|no|never|avoid)\b", w) for w in near):
                out.append(n)
    return list(dict.fromkeys(out))


def wrong_units(answer, source_text):
    """Values given in another unit than the document's: 3.225 inches where the table is in metres."""
    known = {}
    for b in _source_blocks(source_text):
        # "40 to 75 microns": the 40 is in microns too
        text = re.sub(r"(%s)(\s*(?:to|-|\u2013)\s*%s\s*([a-zA-Z%%\u00b0\u00b5]+))" % (NUM, NUM), lambda m: m.group(1) + " " + m.group(3) + m.group(2)
                      if _measure(m.group(3)) and not _cells(b) else m.group(0), b.partition("\n")[2])
        for v, u in _measured(text):
            if u:
                known.setdefault(v, set()).add(u)
        for h, cell in _cells(b):
            # "200 C (MPa)": the value is in MPa, the 200 C says where it applies
            units = {_measure(w) for w in re.findall(r"[a-zA-Z%°µ]+", re.sub(r"\d\s*°?\s*[a-zA-Z]+", " ", h))} - {""}
            for v, _, _ in _numbers(_frac(cell)):
                known.setdefault(abs(v), set()).update(units)
    for _, value, base, _ in rules(source_text, ""):
        known.setdefault(value, set()).update(known.get(base, set()))
    out = []
    for v, u in _measured(_answer_body(answer)):
        units = known.get(v) or next((us for k, us in known.items() if abs(k - v) < 0.006 and v != int(v)), set())
        if u and units and u not in units:
            out.append("%g %s" % (v, u))
    return list(dict.fromkeys(out))


def unknown_codes(answer, source_text):
    """Grades and sizes such as A333 or M24 that stand in neither the sources nor the question."""
    have = {t.lower() for t in re.findall(r"[A-Za-z]{1,4}\d+[A-Za-z]?\b", source_text)}
    return list(dict.fromkeys(t for t in _CODE.findall(_answer_body(answer)) if t.lower() not in have))


def changed_tolerance(answer, source_text):
    """"+1.6 / -0.8" given as "±1.6", or with one half left out."""
    flat = lambda t: re.sub(r"\s+", "", t.replace("+/-", "±"))
    src, ans = flat(source_text), flat(_answer_body(answer))
    bad = [t for t in dict.fromkeys(re.findall(r"±" + NUM, ans)) if not re.search(re.escape(t) + r"(?![\d.]*\d)", src)]
    given = {abs(v) for v, _, _ in _numbers(_answer_body(answer))}
    pairs = {(float(a), float(b)) for a, b in re.findall(r"\+(%s)[^\d+±-]{0,3}[/,]?-(%s)" % (NUM, NUM), src)}
    for a in {a for a, _ in pairs} & given:
        if not any(x == a and b in given for x, b in pairs) and not re.search(r"(?<![\d.+])(?:±)?%g(?![\d.]*\d)" % a, src):
            bad.append("+%g" % a)
    return bad


# ---------- answers written by code, without the model ----------
# Only words that cannot change what is asked. "high", "minimum", "below", "not", "after" must all be accounted for.
_FILLER = set("""the and for what which how many much does have has are was should shall use used using need needed needs
give tell me please with pipe pipes required value per from this that you your can""".split())


def _strict_words(text):
    return {_word(w) for w in re.findall(r"[a-z][a-z-]{2,}|\b(?:od|id|dn|nb|wt|no)\b", text.lower()) if w not in _FILLER}


_CONDITION = re.compile(r"\b(?:sch(?:edule)?|class|grade|rating|material|type|service|condition|method|group|series)\b", re.I)


def direct_value(question, chunks):
    """(value, column, row text, chunk index) when one table cell answers the question and EVERY word and number of the
    question is accounted for by that cell's row, column and heading. Anything left over means None: the model
    answers and is checked. ("20 m high tank" is not "20 m diameter tank".)"""
    if unclear_sign(question) or excluded("", question):
        return None
    fq = _frac(question)
    qtokens, qnums = _tokens(fq), _query_numbers(fq)
    question = re.sub(r"(?i)\bmax\b\.?", "maximum", re.sub(r"(?i)(?<!\d)(?<!\d )\bmin\b\.?", "minimum", question))
    asked, asked_x = _strict_words(question), _strict_words(expand(question))
    found = []
    for n, c in enumerate(chunks):
        if c["kind"] != "table":
            continue
        rows = _upright(_rows(c["text"]))
        if len(rows) < 3 or not all(rows[0]) or len(set(rows[0])) != len(rows[0]):
            continue
        head, body = rows[0], fill_down(rows[2:])
        sized = lambda h: _sized(h) and not _CONDITION.search(h)
        keys = [i for i in range(len(head)) if _is_key(i, [r[i] for r in body]) or _sized(head[i])]
        if foreign_unit(question, head, body, keys):
            continue
        results = [[_cell_match(r[i], head[i], qtokens, qnums) for i in keys] for r in body]
        fits = [(r, [i for i, x in zip(keys, res) if x in (2, 3)], 3 in res) for r, res in zip(body, results)
                if None not in res and max(res, default=0) >= 2]
        stated = [f for f in fits if f[2]]  # "20 and over - welded", and the question says welded
        hits = stated or ([] if any(None not in res and 1 in res for res in results) else fits)
        if len(hits) != 1 or _spanned(fq, head, body, keys):
            continue
        r, by, _ = hits[0]
        # The standard printed in a header is not something the question has to say: the answer shows the whole header.
        measured = lambda v: bool(re.fullmatch(NUM + r"\s*\S+", v)) and any(u for _, u in _measured(v))  # another value, not a condition
        whole = lambda h: re.sub(r"(?i)\b(max|min)\b\.?(?!\s*\))", lambda m: {"max": "maximum", "min": "minimum"}[m.group(1).lower()], h)
        bare = lambda h: _CODE.sub("", re.sub(r"\(.*?\)|\bin (?:mm|inch|m)\b|\bASTM\b", "", whole(h)))
        target = [i for i in range(len(head)) if i not in by and r[i] and _strict_words(bare(head[i]))
                  and _strict_words(bare(head[i])) <= asked_x]
        if len(target) != 1:
            continue
        t = target[0]
        known = _strict_words(expand(" ".join([whole(head[t])] + [head[i] + " " + r[i] for i in by] + [c["heading"], c["name"]])))
        known |= {_word(u) for i in by for u in _label_units(head[i])}
        if asked - known or _range(r[t])[0]:
            continue
        used = {v for i in by for v, us in qnums if us & (_label_units(head[i]) | {_range(r[i])[1]})}
        used |= {_num(x) for i in by for x in re.findall(NUM, r[i])}
        row_tokens = " ".join(_tokens(" ".join(r)))
        if any(v not in used for v, _ in qnums) or any(
                x not in row_tokens for x in qtokens if re.search(r"\d", x) and re.search(r"[a-z#]", x)):
            continue
        if body[-1] is r and not all(x[0] for x in rows[2:]):
            continue  # a merged size at the end of this part: its other rows may stand in the next part
        # What the question did not say is shown with the value: the flange rating, the schedule, the lubricant, "for FRP pipe" in the heading.
        shown = [i for i in range(len(head)) if r[i] and (i == t or i in by or (not sized(head[i]) and not measured(r[i]) and (
            i in keys or _CONDITION.search(head[i]) or (len(r[i]) <= 40 and not re.search(r"\d", r[i])))))]
        row = "; ".join("%s: %s" % (head[i], r[i]) for i in shown)
        if not re.fullmatch(r"(?i)(?:sheet|table)?\s*\d*", c["heading"].strip()) and _strict_words(c["heading"]) - asked_x - _strict_words(expand(" ".join(head[i] for i in shown))):
            row += "; Table: " + re.sub(r"\s*[;:]\s*", ", ", c["heading"])[:90]
        found.append((r[t], head[t], row, n))
    return found[0] if len({f[0] for f in found}) == 1 else None


# ---------- follow-ups understood by code ----------
_ITEM = re.compile(r"\b(?:nps|dn|nb|class|sch(?:edule)?)\s*\d+(?:[ -]\d/\d|\.\d+|/\d+)?[a-z]?\b|\b[a-z]{1,2}\d+[a-z]?\b|\b\d+\s?#|"
                   r"(?:(?<![\w.-])-|\b)\d+(?:\.\d+)?\s*°?\s?[cf]\b|"
                   r"\b\d+(?:[ -]\d/\d|\.\d+|/\d+)?\s*(?:inch(?:es)?\b|in\b|\"|mm\b|m\b)", re.I)
_ASIDE = re.compile(r"^\s*(?:(?:and|ok|okay|so|then)\b[\s,]*)?(?:(?:what|how)\s+about|same\s+for|for|with)?\b", re.I)
_LEANS = set("""it its that this those these they them same one ones other others another also there previous earlier else
instead smaller larger bigger shorter longer then he she both either neither such more less why""".split())


def _shape(item):
    kind = re.sub(r"[\d./ -]+", "9", item.lower())
    return kind.replace("inches", "inch").replace('9"', "9inch").replace("9in", "9inch").replace("inchch", "inch").replace("°", "")


def followup(question, before):
    """"What about M24?" after a question on M20 -> the full question, without the model.
    Returns (question or None, [choices when it could mean more than one thing])."""
    question, before = signs(bounds(question)).strip(), signs(bounds(before))
    lead = _ASIDE.match(question)
    if not lead:
        return None, []
    rest = question[lead.end():].strip(" ?.!,")
    if not lead.group(0).strip() or not rest:
        return None, []
    items = [m.group(0).strip() for m in _ITEM.finditer(rest)]
    left = _strict_words(_ITEM.sub(" ", rest))
    if not items or re.search(r"\d", _ITEM.sub(" ", rest)) or left - _strict_words(before):
        return None, []
    options = [before]
    for it in items:
        spots = [m for m in _ITEM.finditer(before) if _shape(m.group(0).strip()) == _shape(it)]
        if not spots:
            return None, []
        grown = []
        for o in options:
            for s in spots:
                old = s.group(0).strip()
                if o.count(old) == 1:
                    # "above 15 m", then "and for a 10 m tank?": the new size is that size, not everything above it.
                    bound = re.search(r"\b(?:%s|%s|up to|at least)\s+%s" % (_GT, _LT, re.escape(old)), o, re.I)
                    same = bound and re.search(r"\b(?:%s|%s|up to|at least)\s*%s" % (_GT, _LT, re.escape(it)), rest, re.I)
                    grown.append(o.replace(bound.group(0) if bound and not same else old, it))
        options = grown
    options = list(dict.fromkeys(options))
    return (options[0], []) if len(options) == 1 else (None, options[:3])


def stands_alone(question):
    """True when a question asked later in a chat needs nothing from the questions before it."""
    # "a pipe that has a valve" points at nothing earlier; "is that the maximum?" does.
    low = re.sub(r"\b(?!is|was|does|about|for|why|if)([a-z]+) that (?=(?:has|have|is|are|was|runs?|goes|carr|contains?|needs?|operat)\w*)", r"\1 ", question.lower())
    words = re.findall(r"[a-z][a-z-]+", low)
    if not words or set(words) & _LEANS or words[0] in ("and", "or", "but", "so", "for"):
        return False
    return len(_strict_words(question)) + len(_ITEM.findall(question)) >= 4
