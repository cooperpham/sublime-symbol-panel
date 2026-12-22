"""GitHub-style symbol/references panel for Sublime Text 4."""
import os
import re
import threading
import time

import sublime
import sublime_plugin

from . import core

REGION_KEY = "symbol_panel"
DISMISSED_KEY = "symbol_panel.dismissed"
LAYOUT_KEY = "symbol_panel.layout"
PANEL_FLAG = "symbol_panel"
TITLE = "Symbols"

states = {}
dismissed = set()   # ids of windows where the user closed the panel
pending = set()     # ids of windows with a scheduled ensure_panel


class State:
    def __init__(self):
        self.view = None          # code view being analyzed
        self.word = None          # None = on the "All symbols" screen
        self.limit = 0
        self.collapsed = False
        self.filter = ""
        self.project = None       # None | "searching" | (results, truncated)
        self.search_id = 0
        self.typed_at = 0.0         # time of the last code edit
        self.actions = []         # panel href -> (command, args)
        self.phantoms = None
        self.columns = 40         # characters that fit the panel width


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
        state.view = view
        show_word(window, view, word_at(view))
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


def show_word(window, view, word):
    state = state_of(window)
    if state.view and state.view.is_valid() and state.view != view:
        state.view.erase_regions(REGION_KEY)
    if word != state.word or view != state.view:
        state.limit = settings().get("page_size", 10)
        state.collapsed = False
    if word != state.word:
        state.project = None
        state.search_id += 1
    state.view = view
    state.word = word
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
    .title { padding: 8px 0; font-weight: bold; }
    .section { padding: 8px 0 4px 0; }
    .row { padding: 3px 0; }
    .num { color: color(var(--foreground) alpha(0.5)); }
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
        state.columns = max(20, int(panel.viewport_extent()[0] / panel.em_width()) - 11)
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
    state.phantoms.update([sublime.Phantom(sublime.Region(0), html,
                                           sublime.LAYOUT_BLOCK, navigate)])


def close_button(state):
    return link(state, "symbol_panel_close", "✕")


def render_references(state, view):
    word = state.word
    regions = references(view, word)
    out = [
        '<div class="bar muted">{} &nbsp;&nbsp;&nbsp; {}</div>'.format(
            link(state, "symbol_panel_all", "← All symbols"), close_button(state)),
        '<div class="title">{}</div>'.format(core.escape(word)),
        '<div class="bar"><b>{} {}</b> &nbsp;<span class="muted">{}</span>'
        ' &nbsp;&nbsp; {} &nbsp;&nbsp; {}</div>'.format(
            len(regions), "Reference" if len(regions) == 1 else "References",
            link(state, "symbol_panel_search", "Search"),
            link(state, "symbol_panel_step", "▲", {"delta": -1}),
            link(state, "symbol_panel_step", "▼", {"delta": 1})),
        '<div class="section muted">{}</div>'.format(link(
            state, "symbol_panel_collapse",
            ("▸" if state.collapsed else "▾") + " In this file")),
    ]
    if not state.collapsed:
        lines = {}
        for region in regions:
            line = view.line(region)
            lines.setdefault((line.begin(), line.end()), []).append(region)
        for index, ((begin, end), found) in enumerate(sorted(lines.items())):
            if index >= state.limit:
                out.append('<div class="section">{}</div>'.format(
                    link(state, "symbol_panel_more", "↕ Show more")))
                break
            line_region = sublime.Region(begin, end)
            spans = [(r.begin() - begin, r.end() - begin) for r in found]
            code = core.render_line(view.substr(line_region), spans,
                                    syntax_colors(view, line_region), state.columns)
            number = view.rowcol(begin)[0] + 1
            out.append(row(state, number, code, "symbol_panel_goto",
                           {"begin": found[0].begin(), "end": found[0].end()}))

    out.append(render_project(state, view))
    return "".join(out)


def render_project(state, view):
    if state.project is None:
        return '<div class="section">{}</div>'.format(
            link(state, "symbol_panel_search", "⌕ Search for this symbol"))
    if state.project == "searching":
        return '<div class="section muted">Searching project…</div>'

    results, truncated = state.project
    out = ['<div class="section muted">In other files</div>']
    # The current file is already listed under "In this file".
    current = os.path.realpath(view.file_name()) if view.file_name() else None
    results = [r for r in results if os.path.realpath(r[0]) != current]
    if not results:
        out.append('<div class="muted">No other files match.</div>')
    folders = view.window().folders()
    for path, matches in results:
        name = path
        for folder in folders:
            if path.startswith(folder + os.sep):
                name = os.path.relpath(path, folder)
                break
        out.append('<div class="section">{}</div>'.format(core.escape(name)))
        for line_row, col, line, spans in matches:
            out.append(row(state, line_row + 1, core.render_line(line, spans, width=state.columns),
                           "symbol_panel_open",
                           {"path": path, "row": line_row, "col": col}))
    if truncated:
        out.append('<div class="section muted">Too many results, showing only some.</div>')
    return "".join(out)


def render_symbols(state, view):
    out = [
        '<div class="bar"><b>All symbols</b> &nbsp;&nbsp;&nbsp; {}</div>'.format(close_button(state)),
        '<div class="section muted">{}</div>'.format(link(
            state, "symbol_panel_filter",
            "⌕ Filter: " + core.escape(state.filter) if state.filter else "⌕ Filter symbols…")),
    ]
    needle = state.filter.lower()
    found = [(n, r) for n, r in definitions(view) if needle in n.lower()]
    if not found:
        out.append('<div class="muted">No symbols.</div>')
    for name, region in found[:500]:
        number = view.rowcol(region.begin())[0] + 1
        line = view.substr(view.line(region.begin())).expandtabs(4)
        indent = len(line) - len(line.lstrip())
        code = "&nbsp;" * indent + core.escape(name.strip())
        out.append(row(state, number, code, "symbol_panel_symbol",
                       {"begin": region.begin(), "end": region.end()}))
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
        if word and core.is_symbol_word(word):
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
    def run(self):
        state = state_of(self.window)
        state.limit += settings().get("page_size", 10) * 3
        refocus(self.window)
        render(self.window)


class SymbolPanelSearchCommand(sublime_plugin.WindowCommand):
    def run(self):
        window = self.window
        state = state_of(window)
        view = code_view(window)
        if not view or not state.word:
            return
        folders = window.folders()
        if not folders and view.file_name():
            folders = [os.path.dirname(view.file_name())]
        prefs = view.settings()
        skip_dirs = (prefs.get("folder_exclude_patterns") or []) + settings().get("exclude_folders", [])
        skip_files = (prefs.get("file_exclude_patterns") or []) + (prefs.get("binary_file_patterns") or [])
        state.search_id += 1
        search_id, word = state.search_id, state.word
        state.project = "searching"
        refocus(window)
        render(window)

        def cancelled():
            return state.search_id != search_id

        def work():
            found = core.search_folders(word, folders, skip_dirs, skip_files,
                                        cancelled=cancelled)

            def show():
                if not cancelled():
                    state.project = found
                    render(window)

            sublime.set_timeout(show)

        threading.Thread(target=work, daemon=True).start()


class SymbolPanelOpenCommand(sublime_plugin.WindowCommand):
    def run(self, path, row, col):
        self.window.focus_group(0)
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

    def on_selection_modified_async(self, view):
        window = self._window(view)
        if not window or view != window.active_view():
            return
        state = state_of(window)
        # Keep the current word while the user is typing.
        if time.time() - state.typed_at < 0.5:
            return
        word = word_at(view)
        if word and (word != state.word or view != state.view):
            show_word(window, view, word)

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
            word = state.word if state.word and references(view, state.word) else None
            show_word(window, view, word)

    def on_modified(self, view):
        # Runs synchronously so it is recorded before the cursor-move event.
        window = self._window(view)
        if window:
            state_of(window).typed_at = time.time()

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
