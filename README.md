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
- Click a word in the code: the panel lists every use of it in the file and highlights them.
- Click a row to jump to it, `▲` `▼` to step through the matches, `Show more` to see more.
- `Search for this symbol`: search the other files in the project.
- `← All symbols`: the file's symbol list, with a filter.

## Limitations

- Matching is whole-word text search, not semantic: occurrences in comments and strings count too.
- Sublime does not allow custom sidebars, so the panel is a layout column on the right.

## License

[MIT](LICENSE)
