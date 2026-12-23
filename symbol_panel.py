"""GitHub-style symbol/references panel for Sublime Text 4."""
import os
import re
import threading

import sublime
import sublime_plugin

from .lib import core

REGION_KEY = "symbol_panel"
DISMISSED_KEY = "symbol_panel.dismissed"
LAYOUT_KEY = "symbol_panel.layout"
PANEL_FLAG = "symbol_panel"
TITLE = "Symbols"
LOCAL, FILES = ":local", ":files"   # list keys that cannot be file paths

states = {}
dismissed = set()   # ids of windows where the user closed the panel
pending = set()     # ids of windows with a scheduled ensure_panel
index = core.Index()


class State:
    def __init__(self):
        self.view = None          # code view being analyzed
        self.word = None          # None = on the "All symbols" screen
        self.limits = {}          # rows shown per list, after "Show more"
        self.drawn = None         # the screen of the last render, to keep its scroll
        self.collapsed = False
        self.filter = ""
        self.project = None       # None (searching) | (results, truncated)
        self.definitions = []     # [(path or None for the current view, row, col)]
        self.expanded = set()     # other files whose matches are shown
        self.search_id = 0
        self.folded = set()       # rows of the collapsed parents in the symbol tree
        self.opening = None       # file being opened from the panel: keep the symbol
        self.actions = []         # panel href -> (command, args)
        self.phantoms = None
        self.columns = 40         # characters of code that fit the panel width
        self.width = 48           # characters that fit the panel width


def settings():
    return sublime.load_settings("SymbolPanel.sublime-settings")


def state_of(window):
    return states.setdefault(window.id(), State())


def panel_views(window):
    # Found by view setting: view ids change when a session is restored.
    return [v for v in window.views() if v.settings().get(PANEL_FLAG)]


def panel_view(window):
    return next(iter(panel_views(window)), None)


def is_code_view(view):
    return bool(view and view.is_valid() and view.window()
                and view.element() is None
                and not view.settings().get("is_widget")
                and not view.settings().get(PANEL_FLAG))


def code_view(window):
    state = state_of(window)
    if state.view and state.view.is_valid() and state.view.window() == window:
        return state.view
    for group in range(window.num_groups()):
        view = window.active_view_in_group(group)
        if is_code_view(view):
            return view
    return None


# ---------------------------------------------------------------- layout

def setup_panel(panel):
    panel.set_name(TITLE)
    panel.set_scratch(True)
    panel.set_read_only(True)
    for key, value in ((PANEL_FLAG, True), ("gutter", False), ("line_numbers", False),
                       ("highlight_line", False), ("draw_indent_guides", False),
                       ("scroll_past_end", False), ("margin", 0)):
        panel.settings().set(key, value)


def restore_layout(window):
    """Remove the panel column that was added to the window's layout."""
    previous = window.settings().get(LAYOUT_KEY)
    window.settings().erase(LAYOUT_KEY)
    if not previous:
        return
    count = len(previous["cells"])
    if window.num_groups() == count + 1:
        leftovers = window.sheets_in_group(count)
        if leftovers:
            window.move_sheets_to_group(leftovers, 0)
        window.set_layout(previous)


def open_panel(window):
    view = window.active_view()
    active_group = window.active_group()
    # A panel column left behind without its view (restored session).
    restore_layout(window)
    previous = window.layout()
    width = min(max(float(settings().get("width", 0.25)), 0.1), 0.5)
    cols = [c * (1 - width) for c in previous["cols"]] + [1.0]
    rows = previous["rows"]
    cells = previous["cells"] + [[len(cols) - 2, 0, len(cols) - 1, len(rows) - 1]]
    window.set_layout({"cols": cols, "rows": rows, "cells": cells})
    window.settings().set(LAYOUT_KEY, previous)

    # Read-only view + phantom (not an HtmlSheet): links react to the first
    # click even while the code column has focus.
    panel = window.new_file()
    setup_panel(panel)
    window.move_sheets_to_group([panel.sheet()], window.num_groups() - 1)

    state = states[window.id()] = State()
    if is_code_view(view):
        window.focus_view(view)
        show_word(window, view, None)
    else:
        window.focus_group(active_group)
        render(window)


def close_panel(window):
    panels = panel_views(window)
    previous = window.settings().get(LAYOUT_KEY)
    group = window.get_view_index(panels[0])[0] if panels else None
    for panel in panels:
        panel.settings().erase(PANEL_FLAG)
        panel.close()
    if previous and group is not None and group != len(previous["cells"]):
        window.settings().erase(LAYOUT_KEY)  # the user rearranged the columns
    else:
        restore_layout(window)
    for view in window.views():
        view.erase_regions(REGION_KEY)
    states.pop(window.id(), None)


def workspace_of(window):
    return (window.project_file_name(), window.workspace_file_name(), window.folders())


def set_dismissed(window, value):
    """Remember that the user closed the panel in this window."""
    (dismissed.add if value else dismissed.discard)(window.id())
    window.settings().set(DISMISSED_KEY, value)


def is_dismissed(window):
    return window.id() in dismissed or bool(window.settings().get(DISMISSED_KEY))


def ensure_panel(window):
    """Open the panel in this window unless it is there or the user closed it."""
    if not window.is_valid():
        return
    panels = panel_views(window)
    if panels:
        if is_dismissed(window):
            close_panel(window)  # brought back by a saved workspace
            return
        for extra in panels[1:]:
            extra.settings().erase(PANEL_FLAG)
            extra.close()
        if states.get(window.id()) is None or states[window.id()].phantoms is None:
            setup_panel(panels[0])  # restored session: redraw it
            render(window)
        return
    if not settings().get("auto_open", True) or is_dismissed(window):
        return
    # The Settings window has its own two-column layout.
    if any(v.settings().get("edit_settings_view") for v in window.views()):
        return
    open_panel(window)


def schedule_ensure(window):
    """ensure_panel, once the window has finished loading."""
    if not window or window.id() in pending:
        return
    pending.add(window.id())

    def run():
        pending.discard(window.id())
        ensure_panel(window)

    sublime.set_timeout(run, 200)


# ---------------------------------------------------------------- data

def word_at(view):
    if not len(view.sel()):
        return None
    region = view.sel()[0]
    if region.empty():
        region = view.word(region.begin())
    word = view.substr(region)
    return word if core.is_symbol_word(word) else None


def references(view, word):
    return view.find_all(core.word_pattern(word))


def highlight(view, regions):
    view.add_regions(REGION_KEY, regions,
                     scope=settings().get("highlight_scope", "region.yellowish"),
                     flags=sublime.DRAW_NO_OUTLINE)


def is_symbol(view, word):
    """False for keywords, which GitHub does not treat as symbols."""
    point = view.sel()[0].begin() if len(view.sel()) else 0
    return not view.match_selector(
        point, "keyword, storage.modifier, storage.type.function, storage.type.class, "
               "constant.language") or view.substr(view.word(point)) != word


def project_folders(window, view):
    folders = window.folders()
    if not folders and view.file_name():
        folders = [os.path.dirname(view.file_name())]
    return folders


def excludes(view):
    prefs = view.settings()
    skip_dirs = (prefs.get("folder_exclude_patterns") or []) + settings().get("exclude_folders", [])
    skip_files = (prefs.get("file_exclude_patterns") or []) + (prefs.get("binary_file_patterns") or [])
    return skip_dirs, skip_files


def find_definitions(window, view, word):
    """Definitions of `word`: the current view first, then Sublime's index."""
    found = []
    for name, region in definitions(view):
        if word in re.findall(r"\w+", name.split("(")[0]):
            text = view.substr(view.line(region.begin()))
            row, col = view.rowcol(region.begin())
            match = re.compile(core.word_pattern(word)).search(text, col) \
                or re.search(core.word_pattern(word), text)
            if match:
                found.append((None, row, match.start()))
    if hasattr(window, "symbol_locations"):
        current = os.path.realpath(view.file_name()) if view.file_name() else None
        skip_dirs = set(settings().get("exclude_folders", []))
        for location in window.symbol_locations(
                word, sublime.SYMBOL_SOURCE_INDEX, sublime.SYMBOL_TYPE_DEFINITION):
            path = os.path.realpath(location.path)
            if path != current and not skip_dirs.intersection(path.split(os.sep)):
                found.append((path, location.row - 1, location.col - 1))
    return sorted(set(found), key=lambda d: (d[0] is not None, d[0] or "", d[1]))[:20]


def start_search(window):
    """Search the project for the current word, after a short debounce."""
    state = state_of(window)
    state.search_id += 1
    search_id, word, view = state.search_id, state.word, state.view
    if not word or not view:
        return

    def cancelled():
        return state.search_id != search_id or states.get(window.id()) is not state

    def work():
        if cancelled():
            return
        skip_dirs, skip_files = excludes(view)
        found = index.search(word, project_folders(window, view), skip_dirs, skip_files,
                             cancelled=cancelled)

        def show():
            if not cancelled():
                state.project = found
                render(window)

        sublime.set_timeout(show)

    def debounced():
        if not cancelled():
            threading.Thread(target=work, daemon=True).start()

    sublime.set_timeout(debounced, 150)


def show_word(window, view, word):
    state = state_of(window)
    if state.view and state.view.is_valid() and state.view != view:
        state.view.erase_regions(REGION_KEY)
    changed_word = word != state.word
    if changed_word:
        state.limits = {}
    if changed_word or view != state.view:
        state.limits.pop(LOCAL, None)  # "In this file" is now another list
        state.collapsed = False
    changed_view = view != state.view
    state.view = view
    state.word = word
    if changed_word:
        state.project = None
        state.expanded = set()
        start_search(window)
    if word and (changed_word or changed_view):
        state.definitions = find_definitions(window, view, word)
    if word:
        highlight(view, references(view, word))
    else:
        view.erase_regions(REGION_KEY)
    render(window)


def definitions(view):
    """[(name, region)] definitions in the file, according to Sublime's syntax."""
    if hasattr(view, "symbol_regions"):
        return [(s.name, s.region) for s in view.symbol_regions()
                if s.type != sublime.SYMBOL_TYPE_REFERENCE]
    return [(name, region) for region, name in view.symbols()]


def is_code(view):
    """False for prose and data files: their symbols are headings or tables."""
    return not view.match_selector(0, "text, source.toml, source.yaml, source.json")


def symbol_items(view):
    """The file's symbols with what the tree needs to show them."""
    lines = view.substr(sublime.Region(0, view.size())).split("\n")
    code = is_code(view)
    items = []
    for name, region in definitions(view):
        row_number = view.rowcol(region.begin())[0]
        line = lines[row_number].expandtabs(4)
        heading = re.match(r"(#+)\s", line) if not code else None
        short = name.strip()
        if code:
            short = short.split("(")[0].strip() or short
        words = re.findall(r"\w+", short)
        items.append({
            "name": short,
            "label": core.symbol_label(lines, row_number, words[-1]) if code and words else "",
            "indent": len(heading.group(1)) if heading else len(line) - len(line.lstrip()),
            "row": row_number,
            "begin": region.begin(),
            "end": region.end(),
        })
    return items


def syntax_colors(view, line_region):
    background = view.style().get("foreground")
    colors = []
    for region, scope in view.extract_tokens_with_scopes(line_region):
        color = view.style_for_scope(scope).get("foreground")
        if color and color != background:
            colors.append((region.begin() - line_region.begin(),
                           region.end() - line_region.begin(), color))
    return colors


# ---------------------------------------------------------------- HTML rendering

STYLE = """
<style>
    body { margin: 0; padding: 10px 12px; }
    a { text-decoration: none; color: var(--foreground); }
    .muted, .muted a { color: color(var(--foreground) alpha(0.6)); }
    .bar { padding: 6px 0; border-bottom: 1px solid color(var(--foreground) alpha(0.15)); }
    .title { padding: 2px 0 8px 0; font-weight: bold; }
    .section { padding: 8px 0 4px 0; }
    .row { padding: 3px 0; }
    .kind { padding: 10px 0 0 0; color: color(var(--foreground) alpha(0.6)); }
    .head { padding: 10px 0 4px 0; }
    .help { padding: 8px 0; color: color(var(--foreground) alpha(0.6)); }
    .filter { padding: 6px 8px; border: 1px solid color(var(--foreground) alpha(0.3)); border-radius: 6px; }
    .filter a { color: color(var(--foreground) alpha(0.6)); }
    .node { padding: 4px 0; }
    .label { font-size: 0.85em; font-weight: bold; color: color(var(--foreground) alpha(0.6)); }
    .num { color: color(var(--foreground) alpha(0.5)); }
    .more { padding: 6px 0; border-top: 1px solid color(var(--foreground) alpha(0.15));
            border-bottom: 1px solid color(var(--foreground) alpha(0.15)); }
    .hl { background-color: color(var(--yellowish) alpha(0.3)); }
</style>
"""


def link(state, command, label, args=None):
    state.actions.append((command, args or {}))
    return '<a href="{}">{}</a>'.format(len(state.actions) - 1, label)


def row(state, number, code, command, args):
    pad = "&nbsp;" * max(0, 5 - len(str(number)))
    label = '{}<span class="num">{}</span>&nbsp;&nbsp;{}'.format(pad, number, code)
    return '<div class="row">{}</div>'.format(link(state, command, label, args))


def sync_font(source, panel):
    """Give the panel the same font face and size as the code view."""
    for key in ("font_face", "font_size"):
        value = source.settings().get(key)
        if not value:
            panel.settings().erase(key)
        elif panel.settings().get(key) != value:
            panel.settings().set(key, value)


def render(window):
    panel = panel_view(window)
    if not panel:
        return
    state = state_of(window)
    state.actions = []
    view = code_view(window)
    if view:
        sync_font(view, panel)
    if panel.viewport_extent()[0] > 0:
        # 24px of body padding.
        state.width = max(24, int((panel.viewport_extent()[0] - 24) / panel.em_width()) - 1)
        state.columns = max(16, state.width - 8)
    if view is None:
        body = '<div class="muted">Open a file to see its symbols.</div>'
    elif state.word:
        body = render_references(state, view)
    else:
        body = render_symbols(state, view)
    if state.phantoms is None:
        panel.erase_phantoms("symbol_panel")  # stale phantom left over after a plugin reload
        state.phantoms = sublime.PhantomSet(panel, "symbol_panel")

    def navigate(href):
        command, args = state.actions[int(href)]
        window.run_command(command, args)

    html = '<body id="symbol-panel">{}{}</body>'.format(STYLE, body)
    # Replacing the phantom must not move the reader, except to a new screen.
    screen = (state.word, None if state.word or not view else view.id())
    position = panel.viewport_position() if screen == state.drawn else (0.0, 0.0)
    state.drawn = screen
    state.phantoms.update([sublime.Phantom(sublime.Region(0), html,
                                           sublime.LAYOUT_BLOCK, navigate)])
    panel.set_viewport_position(position, False)


def close_button(state):
    return link(state, "symbol_panel_close", "✕")


def title_bar(state, label, length):
    """A header line with the close button on the right."""
    gap = "&nbsp;" * max(1, state.width - length - 1)
    return '<div class="bar">{}{}{}</div>'.format(label, gap, close_button(state))


def code_row(state, view, begin, end, found):
    """A clickable row for a line of the current view."""
    spans = [(r.begin() - begin, r.end() - begin) for r in found]
    line_region = sublime.Region(begin, end)
    code = core.render_line(view.substr(line_region), spans,
                            syntax_colors(view, line_region), state.columns)
    return row(state, view.rowcol(begin)[0] + 1, code, "symbol_panel_goto",
               {"begin": found[0].begin(), "end": found[0].end()})


def file_row(state, path, row_number, line, spans):
    code = core.render_line(line.rstrip("\r"), spans, width=state.columns)
    return row(state, row_number + 1, code, "symbol_panel_open",
               {"path": path, "row": row_number, "col": spans[0][0] if spans else 0})


def relative(view, path):
    for folder in view.window().folders():
        real = os.path.realpath(folder)
        if path.startswith(real + os.sep):
            return os.path.relpath(path, real)
    return path


def heading(state, title, extra=""):
    return '<div class="head"><b>{}</b> &nbsp;&nbsp;{}{}</div>'.format(
        title, '<span class="muted">{}</span>'.format(
            link(state, "symbol_panel_search", "Search")), extra)


def split_references(state, view):
    """The word's matches minus its definitions.

    Returns (regions in the current view, [(path, matches)] in other files).
    """
    word = state.word
    defined = {}
    for path, row_number, col in state.definitions:
        defined.setdefault(path, {})[row_number] = col

    regions = []
    for region in references(view, word):
        row_number, col = view.rowcol(region.begin())
        if defined.get(None, {}).get(row_number) != col:
            regions.append(region)

    others = []
    current = os.path.realpath(view.file_name()) if view.file_name() else None
    for path, matches in (state.project[0] if state.project else []):
        real = os.path.realpath(path)
        if real == current:
            continue
        kept = []
        for row_number, col, line, spans in matches:
            skip = defined.get(real, {}).get(row_number)
            if skip is not None:
                # Drop the one match that is the definition itself.
                closest = min(spans, key=lambda span: abs(span[0] - skip))
                spans = [span for span in spans if span != closest]
            if spans:
                kept.append((row_number, col, line, spans))
        if kept:
            others.append((real, kept))
    return regions, others


def render_definition(state, view):
    word = state.word
    if not state.definitions:
        return '', '<div class="title">{}</div>'.format(core.escape(word))

    rows, last, title = [], "", None
    for path, row_number, col in state.definitions:
        if path is None:
            name = "In this file"
            line = view.substr(view.line(view.text_point(row_number, 0)))
            lines = view.substr(sublime.Region(0, view.line(view.text_point(row_number, 0)).end())).split("\n")
        else:
            name = core.shorten_path(relative(view, path), state.width - 2)
            lines = index.lines(path)
            if row_number >= len(lines):
                continue
            line = lines[row_number]
        if title is None:
            title = core.describe(lines, row_number, word)
        if name != last:
            rows.append('<div class="section muted">{}</div>'.format(core.escape(name)))
            last = name
        match = re.compile(core.word_pattern(word)).search(line, col)
        spans = [match.span()] if match else []
        if path is None:
            begin = view.text_point(row_number, 0)
            end = view.line(begin).end()
            found = [sublime.Region(begin + a, begin + b) for a, b in spans] \
                or [sublime.Region(begin, begin)]
            rows.append(code_row(state, view, begin, end, found))
        else:
            rows.append(file_row(state, path, row_number, line, spans))

    kind, qualified = title or ("symbol", word)
    head = '<div class="kind">{}</div><div class="title">{}</div>'.format(
        core.escape(kind), core.escape(qualified))
    return heading(state, "Definition") + "".join(rows), head


def shown(state, key):
    """How many rows of the list `key` are visible."""
    return state.limits.get(key) or settings().get("page_size", 10)


def more_row(state, key):
    return '<div class="more muted">{}</div>'.format(
        link(state, "symbol_panel_more", "↕ Show more", {"key": key}))


def render_references(state, view):
    definition, title = render_definition(state, view)
    regions, others = split_references(state, view)
    total = len(regions) + sum(len(spans) for _, matches in others for _, _, _, spans in matches)
    truncated = bool(state.project and state.project[1])
    arrows = ' &nbsp;&nbsp;{} &nbsp;&nbsp;{}'.format(
        link(state, "symbol_panel_step", "▲", {"delta": -1}),
        link(state, "symbol_panel_step", "▼", {"delta": 1}))
    count = "{}{} {}".format(total, "+" if truncated else "",
                             "Reference" if total == 1 else "References")
    out = [
        title_bar(state, link(state, "symbol_panel_all", "← All symbols"), len("← All symbols")),
        title,
        definition,
        heading(state, count, arrows),
    ]
    if regions:
        out.append('<div class="section muted">{}</div>'.format(link(
            state, "symbol_panel_collapse",
            ("▸" if state.collapsed else "▾") + " In this file")))
    if regions and not state.collapsed:
        lines = {}
        for region in regions:
            line = view.line(region)
            lines.setdefault((line.begin(), line.end()), []).append(region)
        for number, ((begin, end), found) in enumerate(sorted(lines.items())):
            if number >= shown(state, LOCAL):
                out.append(more_row(state, LOCAL))
                break
            out.append(code_row(state, view, begin, end, found))

    if state.project is None:
        out.append('<div class="section muted">Searching project…</div>')
    for path, matches in others[:shown(state, FILES)]:
        number = str(sum(len(m[3]) for m in matches))
        opened = path in state.expanded
        room = state.width - len(number) - 4
        name = core.shorten_path(relative(view, path), room)
        label = "{}&nbsp;{}{}<b>{}</b>".format(
            "▾" if opened else "▸", core.escape(name),
            "&nbsp;" * max(1, room - len(name) + 2), number)
        out.append('<div class="row">{}</div>'.format(
            link(state, "symbol_panel_expand", label, {"path": path})))
        if opened:
            for row_number, _, line, spans in matches[:shown(state, path)]:
                out.append(file_row(state, path, row_number, line, spans))
            if len(matches) > shown(state, path):
                out.append(more_row(state, path))
    if len(others) > shown(state, FILES):
        out.append(more_row(state, FILES))
    if truncated:
        out.append('<div class="section muted">Too many results, showing only some.</div>')
    out.append('<div class="section">{}</div>'.format(
        link(state, "symbol_panel_search", "⌕ Search for this symbol")))
    return "".join(out)


def render_symbols(state, view):
    out = [
        title_bar(state, "<b>Symbols</b>", len("Symbols")),
        '<div class="help">Find definitions and references for functions and other symbols '
        'in this file by clicking a symbol below or in the code.</div>',
        '<div class="filter">{}</div>'.format(link(
            state, "symbol_panel_filter",
            "⌕ " + core.escape(state.filter) if state.filter else "⌕ Filter symbols")),
    ]
    items = symbol_items(view)
    shown = core.build_tree(items, state.filter)
    if not shown:
        out.append('<div class="node muted">No symbols.</div>')
    count = 0
    for item in shown:
        # Filtering opens every parent so that the matches are visible.
        if not state.filter and any(items[p]["row"] in state.folded for p in item["parents"]):
            continue
        count += 1
        if count > 500:
            out.append('<div class="node muted">Too many symbols, showing only some.</div>')
            break
        chevron = "&nbsp;&nbsp;"
        if item["has_children"]:
            closed = item["row"] in state.folded and not state.filter
            chevron = link(state, "symbol_panel_fold", "▸" if closed else "▾",
                           {"row": item["row"]}) + "&nbsp;"
        room = state.width - 3 * item["depth"] - len(item["label"]) - 3
        name = item["name"]
        if len(name) > room:
            name = name[:max(1, room - 1)] + "…"
        label = '<span class="label">{}</span>&nbsp;'.format(item["label"]) if item["label"] else ""
        out.append('<div class="node">{}{}{}</div>'.format(
            "&nbsp;" * 3 * item["depth"], chevron,
            link(state, "symbol_panel_symbol", label + core.escape(name),
                 {"begin": item["begin"], "end": item["end"]})))
    return "".join(out)


# ---------------------------------------------------------------- commands

def refocus(window):
    view = code_view(window)
    if view:
        window.focus_view(view)


def reveal(window, view, begin, end):
    window.focus_view(view)
    region = sublime.Region(begin, end)
    view.sel().clear()
    view.sel().add(region)
    view.show_at_center(region)


class SymbolPanelToggleCommand(sublime_plugin.WindowCommand):
    def run(self):
        if panel_view(self.window):
            set_dismissed(self.window, True)
            close_panel(self.window)
        else:
            set_dismissed(self.window, False)
            open_panel(self.window)


class SymbolPanelCloseCommand(sublime_plugin.WindowCommand):
    def run(self):
        view = code_view(self.window)
        set_dismissed(self.window, True)
        close_panel(self.window)
        if view:
            self.window.focus_view(view)


class SymbolPanelAllCommand(sublime_plugin.WindowCommand):
    def run(self):
        view = code_view(self.window)
        if view:
            state_of(self.window).filter = ""
            self.window.focus_view(view)
            show_word(self.window, view, None)


class SymbolPanelFilterCommand(sublime_plugin.WindowCommand):
    def run(self):
        state = state_of(self.window)

        def apply(text):
            state.filter = text
            render(self.window)

        def done(text):
            apply(text)
            view = code_view(self.window)
            if view:
                self.window.focus_view(view)

        self.window.show_input_panel("Filter symbols:", state.filter, done, apply, None)


class SymbolPanelSymbolCommand(sublime_plugin.WindowCommand):
    """Click a symbol on the All symbols screen: jump to it and show its references."""

    def run(self, begin, end):
        view = code_view(self.window)
        if not view:
            return
        words = re.findall(r"\w+", view.substr(sublime.Region(begin, end)))
        word = words[-1] if words else None
        reveal(self.window, view, begin, end)
        if word and core.is_symbol_word(word) and is_code(view):
            show_word(self.window, view, word)


class SymbolPanelGotoCommand(sublime_plugin.WindowCommand):
    def run(self, begin, end):
        view = code_view(self.window)
        if view:
            reveal(self.window, view, begin, end)


class SymbolPanelStepCommand(sublime_plugin.WindowCommand):
    def run(self, delta):
        view = code_view(self.window)
        state = state_of(self.window)
        if not view or not state.word:
            return
        regions = references(view, state.word)
        if not regions:
            return
        point = view.sel()[0].begin() if len(view.sel()) else 0
        if delta > 0:
            index = next((i for i, r in enumerate(regions) if r.begin() > point), 0)
        else:
            before = [i for i, r in enumerate(regions) if r.end() < point
                      or r.begin() < point and not r.contains(point)]
            index = before[-1] if before else len(regions) - 1
        reveal(self.window, view, regions[index].begin(), regions[index].end())


class SymbolPanelCollapseCommand(sublime_plugin.WindowCommand):
    def run(self):
        state = state_of(self.window)
        state.collapsed = not state.collapsed
        refocus(self.window)
        render(self.window)


class SymbolPanelMoreCommand(sublime_plugin.WindowCommand):
    def run(self, key):
        state = state_of(self.window)
        state.limits[key] = shown(state, key) + settings().get("page_size", 10)
        refocus(self.window)
        render(self.window)


class SymbolPanelSearchCommand(sublime_plugin.WindowCommand):
    """Open Sublime's Find in Files with the current word."""

    def run(self):
        word = state_of(self.window).word
        if not word:
            return
        refocus(self.window)
        self.window.run_command("show_panel", {"panel": "find_in_files"})
        self.window.run_command("select_all")
        self.window.run_command("insert", {"characters": word})


class SymbolPanelFoldCommand(sublime_plugin.WindowCommand):
    def run(self, row):
        state = state_of(self.window)
        state.folded ^= {row}
        refocus(self.window)
        render(self.window)


class SymbolPanelExpandCommand(sublime_plugin.WindowCommand):
    def run(self, path):
        state = state_of(self.window)
        state.expanded ^= {path}
        refocus(self.window)
        render(self.window)


class SymbolPanelOpenCommand(sublime_plugin.WindowCommand):
    def run(self, path, row, col):
        self.window.focus_group(0)
        state_of(self.window).opening = os.path.realpath(path)
        self.window.open_file("{}:{}:{}".format(path, row + 1, col + 1),
                              sublime.ENCODED_POSITION)


# ---------------------------------------------------------------- events

class SymbolPanelListener(sublime_plugin.EventListener):
    def _window(self, view):
        window = view.window()
        if not window or panel_view(window) is None:
            return None
        return window if is_code_view(view) else None

    def on_pre_close(self, view):
        window = view.window()
        if not window or not view.settings().get(PANEL_FLAG):
            return
        # Closed from outside the plugin: Cmd+W, the tab's close button, or a
        # project switch. Only the first two keep the same workspace.
        before = workspace_of(window)

        def cleanup():
            if not window.is_valid() or panel_views(window):
                return
            restore_layout(window)
            states.pop(window.id(), None)
            if workspace_of(window) == before:
                set_dismissed(window, True)
            else:
                schedule_ensure(window)

        sublime.set_timeout(cleanup, 50)

    def on_post_save_async(self, view):
        # Search again so that counts follow the saved file.
        index.forget_listings()
        for window in sublime.windows():
            state = states.get(window.id())
            if state and state.word and panel_view(window):
                if state.view and state.view.is_valid():
                    state.definitions = find_definitions(window, state.view, state.word)
                start_search(window)
                render(window)

    def on_new_window_async(self, window):
        schedule_ensure(window)

    def on_load_project_async(self, window):
        schedule_ensure(window)

    def on_post_window_command(self, window, command, args):
        if command in ("prompt_open_project_or_workspace", "open_project_or_workspace",
                       "prompt_switch_project_or_workspace", "prompt_select_workspace",
                       "open_recent_project_or_workspace", "close_workspace",
                       "close_project", "prompt_add_folder"):
            schedule_ensure(window)

    def on_post_text_command(self, view, command_name, args):
        # A mouse click in the code picks the symbol under it. Moving the
        # caret in any other way, or just opening a file, does not.
        if command_name != "drag_select":
            return
        window = self._window(view)
        if not window:
            return
        word = word_at(view)
        state = state_of(window)
        if word and (word != state.word or view != state.view) and is_symbol(view, word):
            show_word(window, view, word)

    def on_load_async(self, view):
        window = self._window(view)
        if window and state_of(window).view == view:
            refresh_view(window, view)

    def on_close(self, view):
        for window in sublime.windows():
            state = states.get(window.id())
            if state and state.view == view:
                state.view = None
                state.word = None
                schedule_render(window)

    def on_activated_async(self, view):
        schedule_ensure(view.window())
        window = self._window(view)
        if not window:
            return
        panel = panel_view(window)
        if not panel:
            return
        if window.get_view_index(view)[0] == window.get_view_index(panel)[0]:
            # A new file opened in the panel column: move it to the code column.
            window.move_sheets_to_group([view.sheet()], 0)
            window.focus_view(view)
        state = state_of(window)
        if view != state.view:
            state.filter = ""
            state.folded = set()
            # Only a row clicked in the panel carries the symbol to another file.
            keep = state.opening and view.file_name() \
                and os.path.realpath(view.file_name()) == state.opening
            state.opening = None
            show_word(window, view, state.word if keep else None)

    def on_modified_async(self, view):
        window = self._window(view)
        if not window:
            return
        count = view.change_count()

        def refresh():
            state = state_of(window)
            if view.is_valid() and view.change_count() == count and state.view == view:
                if state.word:
                    highlight(view, references(view, state.word))
                render(window)

        sublime.set_timeout_async(refresh, 400)


def refresh_view(window, view):
    """Redraw once the file's text and symbols are there."""
    state = state_of(window)

    def refresh():
        if view.is_valid() and state.view == view:
            if state.word:
                state.definitions = find_definitions(window, view, state.word)
                highlight(view, references(view, state.word))
            render(window)

    sublime.set_timeout(refresh)
    sublime.set_timeout(refresh, 600)  # symbols can arrive after the text


def schedule_render(window):
    sublime.set_timeout(lambda: render(window), 100)


def render_all():
    for window in sublime.windows():
        if panel_view(window):
            render(window)


def plugin_loaded():
    # On zoom or preference changes, redraw so the panel follows the font.
    preferences = sublime.load_settings("Preferences.sublime-settings")
    preferences.clear_on_change(PANEL_FLAG)
    preferences.add_on_change(PANEL_FLAG, lambda: sublime.set_timeout(render_all, 100))
    # Open (or redraw, after a restart) the panel in every window.
    for window in sublime.windows():
        schedule_ensure(window)


def plugin_unloaded():
    sublime.load_settings("Preferences.sublime-settings").clear_on_change(PANEL_FLAG)
