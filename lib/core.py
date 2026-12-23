"""Pure Python logic (no Sublime dependency): searching and HTML rendering."""
import fnmatch
import html
import os
import re
import threading
import time

MAX_FILE_BYTES = 1024 * 1024
MAX_MATCHES = 2000
MAX_CACHE_BYTES = 300 * 1024 * 1024
LISTING_TTL = 15  # seconds before the folders are walked again

CONTAINER = re.compile(
    r"\b(class|struct|interface|enum|trait|impl|record|module|object)\b"
    r"(?:\s*<[^>]*>)?\s+(?:[\w.:<>]+\s+for\s+)?([A-Za-z_]\w*)")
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


def shorten_path(path, width):
    """Cut a path from the left so it fits `width` characters."""
    if len(path) <= width:
        return path
    return "\u2026" + path[-(max(width, 2) - 1):]


def _indent(line):
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def describe(lines, row, word):
    """(kind, qualified name) of the definition of `word` on lines[row].

    The enclosing type is the nearest less indented class-like line above.
    """
    if not 0 <= row < len(lines):
        return "symbol", word
    line = lines[row]
    declared = re.search(
        r"\b(class|struct|interface|enum|trait|record|namespace|module|type|object)\s+"
        + re.escape(word) + r"\b", line)
    container = None
    indent = _indent(line)
    for above in range(row - 1, -1, -1):
        text = lines[above]
        stripped = text.strip()
        if not stripped or stripped.startswith(("//", "#", "*", "/*", "{", "}", "[", "@")):
            continue
        if _indent(text) < indent:
            found = CONTAINER.search(text)
            if found:
                container = found.group(2)
                break
            indent = _indent(text)
    receiver = re.match(r"\s*func\s*\(\s*\w*\s*\*?\s*(\w+)", line)  # Go methods
    if receiver:
        container = receiver.group(1)
    called = re.search(re.escape(word) + r"\s*(<[^()]*>)?\s*\(", line)
    if declared:
        kind = declared.group(1)
    elif called:
        kind = "method" if container else "function"
    else:
        kind = "property" if container else "variable"
    return kind, "{}::{}".format(container, word) if container else word


def symbol_label(lines, row, word):
    """The short kind shown in the symbol tree: class, func, enum, ..."""
    line = lines[row] if 0 <= row < len(lines) else ""
    declared = re.search(
        r"\b(class|struct|interface|enum|trait|record|namespace|module|type|object|impl|const)\b", line)
    if declared and re.search(re.escape(word), line[declared.end():]):
        return declared.group(1)
    kind = describe(lines, row, word)[0]
    if kind in ("method", "function"):
        return "func"
    return "var" if kind in ("property", "variable") else kind


def build_tree(items, needle=""):
    """Nest symbols by indentation and filter them.

    items: dicts with "name" and "indent", in file order. Returns the items to
    show, each with "depth", "parents" (indexes into items) and "has_children".
    With a needle, matching symbols keep their parents.
    """
    stack = []
    for number, item in enumerate(items):
        while stack and items[stack[-1]]["indent"] >= item["indent"]:
            stack.pop()
        item.update(number=number, depth=len(stack), parents=list(stack), has_children=False)
        if stack:
            items[stack[-1]]["has_children"] = True
        stack.append(number)
    needle = needle.lower()
    keep = set()
    for item in items:
        if needle in item["name"].lower():
            keep.update(item["parents"] + [item["number"]])
    return [item for item in items if item["number"] in keep]


class Index:
    """Project files, with their contents cached until they change on disk."""

    def __init__(self):
        self.listings = {}  # (folders, excludes) -> (time, paths)
        self.cache = {}     # path -> (mtime, size, data)
        self.cached_bytes = 0
        self.lock = threading.Lock()

    def paths(self, folders, skip_dirs, skip_files):
        key = (tuple(folders), tuple(skip_dirs), tuple(skip_files))
        with self.lock:
            listing = self.listings.get(key)
        if listing and time.time() - listing[0] < LISTING_TTL:
            return listing[1]
        seen, paths = set(), []
        for folder in folders:
            for root, dirs, files in os.walk(folder):
                dirs[:] = sorted(d for d in dirs if not _excluded(d, skip_dirs))
                for name in sorted(files):
                    if _excluded(name, skip_files):
                        continue
                    path = os.path.join(root, name)
                    if os.path.islink(path):
                        path = os.path.realpath(path)
                    if path not in seen:
                        seen.add(path)
                        paths.append(path)
        with self.lock:
            self.listings[key] = (time.time(), paths)
        return paths

    def forget_listings(self):
        with self.lock:
            self.listings.clear()

    def read(self, path):
        """The bytes of a text file, or None if it is missing, big or binary."""
        try:
            info = os.stat(path)
        except OSError:
            return None
        entry = self.cache.get(path)
        if entry and entry[0] == info.st_mtime and entry[1] == info.st_size:
            return entry[2]
        if info.st_size > MAX_FILE_BYTES or not os.path.isfile(path):
            return None
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return None
        if b"\0" in data:
            data = None
        with self.lock:
            if data is None or self.cached_bytes + len(data) <= MAX_CACHE_BYTES:
                old = self.cache.get(path)
                self.cached_bytes -= len(old[2] or b"") if old else 0
                self.cache[path] = (info.st_mtime, info.st_size, data)
                self.cached_bytes += len(data or b"")
        return data

    def lines(self, path):
        data = self.read(path)
        return [] if data is None else data.decode("utf-8", errors="replace").split("\n")

    def search(self, word, folders, skip_dirs=(), skip_files=(),
               cancelled=lambda: False):
        """Search for `word` in the project folders.

        Returns (results, truncated); results is a list of (path, [(row, col, line, spans)]).
        """
        regex = re.compile(word_pattern(word))
        needle = word.encode("utf-8")
        results = []
        total = 0
        for path in self.paths(folders, skip_dirs, skip_files):
            if cancelled():
                return results, True
            data = self.read(path)
            if data is None or needle not in data:
                continue
            matches = []
            for row, line in enumerate(data.decode("utf-8", errors="replace").split("\n")):
                if word not in line:
                    continue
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
