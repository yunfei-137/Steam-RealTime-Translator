"""English display boundaries and conservative OCR reconciliation."""
import re

END=re.compile(r"""(?<!\.)[.?!]+["'”’)]*(?=\s|$)""")
ABBR=re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|vs|etc)|\b(?:[A-Za-z]\.)+[A-Za-z]|\b[A-Z])\.$",re.I)


def terminal(text):
    return bool(re.search(r"""(?<!\.)[.!?]["'’”)]*$""",text) and not ABBR.search(text))


def sentences(text):
    if not re.search(r"""[.!?]["'”’)]*\s""",text):
        return [text]
    start=0
    rows=[]
    for m in END.finditer(text):
        head=text[start:m.end()].strip()
        if not head or '...' in m[0] or ABBR.search(head):
            continue
        if head.count('"')%2 or head.count('“')>head.count('”'):
            continue
        rows.append(head)
        start=m.end()
    if text[start:].strip():
        rows.append(text[start:].strip())
    return rows or [text]


QUOTES=str.maketrans({'“':'"','”':'"','’':"'"})
PAIR=re.compile(r'(?<![\w$])11\s*([A-Za-z][^"\d]{1,100}?[.?!])\s*11(?![\w:%])')


def reconcile_quotes(raw,second):
    """Require two matching quotation marks and identical interior words."""
    if not second or not PAIR.search(raw):
        return raw
    fixed=PAIR.sub(r'"\1"',raw)
    fold=lambda s:re.sub(r"\s+","",s.translate(QUOTES)).casefold()
    return fixed if fold(fixed)==fold(second) else raw
