"""Reference solution for the _demo pack: dash-list text -> sorted CSV.

Transformation (pinned in CONTRACT.md):

- Input: a .txt, one entry per line: ``- YYYY-MM-DD [tag] text``. Blank lines
  and non-matching lines are ignored.
- Output: CSV with LF endings, header ``date,label``, then one row per matching
  line ``date,tag``, sorted by date ascending with ties keeping input order
  (stable sort). Exactly one trailing newline.
- The CSV is written to the output path *and* printed to stdout.

Usage: python example_solution.py <input.txt> <output.csv>

This is the shipped reference spec: an operator can run the demo by hand with
``python example_solution.py goldens/in2.txt /tmp/out.csv``.
"""

import re
import sys

# ``- 2026-01-03 [work] wrote the spine``
#  ^ date  ^tag^
_PATTERN = re.compile(r"^-\s+(\d{4}-\d{2}-\d{2})\s+\[(\w+)\]\s+(.*)$")


def solve(src, dst):
    rows = []
    for line in open(src, encoding="utf-8").read().splitlines():
        m = _PATTERN.match(line)
        if m:
            rows.append((m.group(1), m.group(2)))
    rows.sort(key=lambda r: r[0])  # stable: ties keep input order
    out = "date,label\n" + "".join("%s,%s\n" % (d, t) for d, t in rows)
    with open(dst, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    sys.stdout.write(out)


if __name__ == "__main__":
    solve(sys.argv[1], sys.argv[2])