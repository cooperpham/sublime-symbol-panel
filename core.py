"""Pure Python logic (no Sublime dependency): searching and HTML rendering."""
import fnmatch
import html
import os
import re

MAX_FILE_BYTES = 1024 * 1024
MAX_MATCHES = 500
SNIPPET_WIDTH = 60


def word_pattern(word):
    """Whole-word regex. Adds \\b only next to a leading/trailing word character."""
    pattern = re.escape(word)
    if re.match(r"\w", word[0]):
        pattern = r"\b" + pattern
    if re.match(r"\w", word[-1]):
        pattern = pattern + r"\b"
    return pattern


def is_symbol_word(word):
    return bool(re.fullmatch(r"\w+", word)) and not word.isdigit()


def clip(line, spans, width=SNIPPET_WIDTH):
    """Strip indentation and clip a long line around the first match.

    Returns (start, end): the slice of `line` to display.
    """
    start = len(line) - len(line.lstrip())
    end = len(line.rstrip())
    if end - start > width and spans:
        start = max(start, min(spans[0][0] - width // 3, end - width))
    return start, min(end, start + width)


def escape(text):
    return html.escape(text.replace("\t", "    ")).replace(" ", "&nbsp;")


def render_line(line, spans, colors=(), width=SNIPPET_WIDTH):
    """HTML for one line of code.

    spans: (a, b) ranges to highlight. colors: (a, b, color) syntax ranges.
    """
    start, end = clip(line, spans, width)
    cuts = {start, end}
    for item in list(spans) + list(colors):
        cuts.update(p for p in item[:2] if start < p < end)
    cuts = sorted(cuts)

    out = []
    if start > len(line) - len(line.lstrip()):
        out.append("…")
    for a, b in zip(cuts, cuts[1:]):
        piece = escape(line[a:b])
        color = next((c for x, y, c in colors if x <= a and b <= y), None)
        classes = ' class="hl"' if any(x <= a and b <= y for x, y in spans) else ""
        style = ' style="color: {}"'.format(color) if color else ""
        out.append("<span{}{}>{}</span>".format(classes, style, piece))
    if end < len(line.rstrip()):
        out.append("…")
    return "".join(out)


def _excluded(name, patterns):
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def search_folders(word, folders, skip_dirs=(), skip_files=(),
                   cancelled=lambda: False):
    """Search for `word` in the project folders.

    Returns (results, truncated); results is a list of (path, [(row, col, line, spans)]).
    """
    regex = re.compile(word_pattern(word))
    seen = set()
    results = []
    total = 0
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not _excluded(d, skip_dirs))
            for name in sorted(files):
                if cancelled():
                    return results, True
                if _excluded(name, skip_files):
                    continue
                path = os.path.join(root, name)
                real = os.path.realpath(path)
                if real in seen:
                    continue
                seen.add(real)
                try:
                    if not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE_BYTES:
                        continue
                    with open(path, "rb") as f:
                        data = f.read()
                except OSError:
                    continue
                if b"\0" in data:
                    continue
                matches = []
                text = data.decode("utf-8", errors="replace")
                for row, line in enumerate(text.split("\n")):
                    line = line.rstrip("\r")
                    spans = [m.span() for m in regex.finditer(line)]
                    if spans:
                        matches.append((row, spans[0][0], line, spans))
                        total += len(spans)
                        if total >= MAX_MATCHES:
                            break
                if matches:
                    results.append((path, matches))
                if total >= MAX_MATCHES:
                    return results, True
    return results, False
