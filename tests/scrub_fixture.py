"""Replace DCS text in saved service pages with placeholder words, keeping the markup.

Run on every new fixture before committing it: python tests/scrub_fixture.py tests/fixtures/<page>.html

Text nodes of more than MAX_KEEP words become lorem-style words (same count, capitals and
punctuation kept), so hymn texts, readings and rubrics are not reproduced. Scripts and
comments are dropped. Short labels ("Mode pl. 4", "Glory.", "Both now.") stay.
"""
import re, sys, zlib
from pathlib import Path

MAX_KEEP = 5
VOCAB = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut "
         "labore et dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris "
         "nisi aliquip ex ea commodo consequat duis aute irure in reprehenderit voluptate velit esse "
         "cillum fugiat nulla pariatur excepteur sint occaecat cupidatat non proident sunt culpa qui "
         "officia deserunt mollit anim id est laborum curabitur pretium tincidunt lacus nunc pulvinar "
         "sapien vitae ligula porta mauris viverra semper fusce faucibus orci luctus ultrices posuere "
         "cubilia curae donec quam felis gravida morbi tristique senectus netus malesuada fames turpis "
         "egestas pellentesque habitant").split()
WORD = re.compile(r"(&#?\w+;)|([^\W\d_]+(?:['’][^\W\d_]+)?)")

BY_LEN = {}
for v in VOCAB:
    BY_LEN.setdefault(len(v), []).append(v)
LONG = "".join(VOCAB)

def fake(m):
    if m.group(1):
        return m.group(1)
    w = m.group(2)
    h = zlib.crc32(w.lower().encode())
    # same length as the original, so page layout stays close to the real page
    pool = BY_LEN.get(len(w))
    r = pool[h % len(pool)] if pool else LONG[h % 100:h % 100 + len(w)]
    return r.capitalize() if w[0].isupper() else r

def text_node(m):
    t = m.group(1)
    n = sum(1 for x in WORD.finditer(t) if x.group(2))
    return ">" + (WORD.sub(fake, t) if n > MAX_KEEP else t) + "<"

def scrub(html):
    html = re.sub(r"<script\b[\s\S]*?</script>", "", html)
    html = re.sub(r"<!--[\s\S]*?-->", "", html)
    head, sep, body = html.partition("<body")
    return head + sep + re.sub(r">([^<]+)<", text_node, body)

for p in map(Path, sys.argv[1:]):
    p.write_text(scrub(p.read_text(encoding="utf-8")), encoding="utf-8", newline="")
