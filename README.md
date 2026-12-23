# Symbol Panel

A GitHub-style references panel for Sublime Text 4.

## Installation

Clone into Sublime Text's `Packages` folder as `SymbolPanel`.

macOS:

```sh
git clone https://github.com/cooperpham/sublime-symbol-panel.git \
  ~/Library/Application\ Support/Sublime\ Text/Packages/SymbolPanel
```

Linux:

```sh
git clone https://github.com/cooperpham/sublime-symbol-panel.git \
  ~/.config/sublime-text/Packages/SymbolPanel
```

Windows (PowerShell):

```powershell
git clone https://github.com/cooperpham/sublime-symbol-panel.git "$env:APPDATA\Sublime Text\Packages\SymbolPanel"
```

## Usage

- The panel opens automatically in every window and project. Close it and it stays closed in that window. To turn this off, set `"auto_open": false` in `SymbolPanel.sublime-settings`.
- `Cmd+Option+O` (Windows/Linux: `Ctrl+Alt+O`) toggles the panel, or use the Command Palette: `Symbol Panel`.
- Opening or switching to a file lists its symbols as a tree, with a filter. Click a name to jump to it.
- Click a symbol in the code: the panel shows its kind and qualified name, its definition, and its references across the project.
- References in the current file are listed first; every other file is a collapsed row with a match count. Click it to expand.
- Long lists stop at 10 rows (`page_size`); `↕ Show more` adds the next rows of that list.
- Click a row to jump to it, `▲` `▼` to step through the matches in the current file.
- `Search`: open Sublime's Find in Files with the symbol.
- `← All symbols`: back to the file's symbol tree.

## Limitations

- References are whole-word text matches, not semantic: occurrences in comments and strings count too.
- Definitions come from Sublime's symbol index, so they need the files to be inside the project folders.
- Sublime does not allow custom sidebars, so the panel is a layout column on the right.

## License

[MIT](LICENSE)
