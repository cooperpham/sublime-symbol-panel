# Symbol Panel

A GitHub-style symbols and references panel for Sublime Text 4. It lists the symbols of the current file and, for any symbol, its definition and its references across the project.

## Requirements

- Sublime Text 4 (build 4107 or later). Tested on build 4215 on macOS; Linux and Windows have not been tested.
- Git, to install and update. The package is not on Package Control.

## Installation

Clone the repository into Sublime Text's `Packages` folder as `SymbolPanel`. `Preferences > Browse Packages…` opens that folder.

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

The panel appears as soon as the package loads. It is an extra layout column on the right.

## Usage

### Open and close

- The panel opens automatically in every window and project.
- `Cmd+Option+O` (Windows and Linux: `Ctrl+Alt+O`) toggles it, as does `Symbol Panel: Toggle` in the Command Palette.
- Closing it (`✕`, closing its tab, or the shortcut) keeps it closed in that window until you toggle it on again.

### All symbols

- Opening or switching to a file lists its symbols as a tree. `▾` and `▸` fold a parent.
- `Filter symbols` narrows the list and keeps the parents of the matches.
- Click a name to jump to it. In a code file this also shows its references.

### Definition and references

- Click a symbol in the code to see its kind and qualified name, its definition, and its references across the project. Moving the caret with the keyboard does not change the symbol.
- References in the current file are listed first. Every other file is a collapsed row with a match count; click it to expand.
- Click a row to jump to it. `▲` and `▼` step through the matches in the current file.
- Long lists show 10 rows at first; `↕ Show more` adds the next 10 to that list.
- `Search` opens Find in Files with the symbol.
- `← All symbols` (also in the Command Palette as `Symbol Panel: All symbols`) goes back to the tree.

The panel uses the font face and size of your code.

## Settings

To change a setting, create `SymbolPanel.sublime-settings` in the `Packages/User` folder and add only the keys you want to override. Editing the file inside the package would get in the way of updates.

| Key | Default | Meaning |
| --- | --- | --- |
| `auto_open` | `true` | Open the panel automatically |
| `width` | `0.25` | Share of the window width, from 0.1 to 0.5 |
| `page_size` | `10` | Rows shown before `Show more`, and added by each click |
| `highlight_scope` | `"region.yellowish"` | Color scope used to highlight the symbol in the code |
| `exclude_folders` | `.git`, `node_modules`, `dist`, `build`, … | Folder names skipped by the search; your value replaces the whole list |

Sublime's `folder_exclude_patterns`, `file_exclude_patterns` and `binary_file_patterns` are respected too.

## Key binding conflict on macOS

`Cmd+Option+O` replaces Sublime's default shortcut for overwrite mode. To get that back, and to move the panel to another key, add this to `Preferences > Key Bindings`, with any free key for the second line:

```json
{ "keys": ["super+alt+o"], "command": "toggle_overwrite" },
{ "keys": ["ctrl+super+o"], "command": "symbol_panel_toggle" }
```

## Updating

Run `git pull` in the `SymbolPanel` folder. If the panel does not refresh, restart Sublime Text.

## Uninstalling

1. Close the panel in each open window, so that its column is removed. To remove a column that is left over, use `View > Layout > Single`.
2. Delete the `SymbolPanel` folder from `Packages`, and `SymbolPanel.sublime-settings` from `Packages/User` if you created it.

## Limitations

- References are whole-word text matches, not semantic: comments, strings and unrelated symbols with the same name count too.
- The search reads files from disk, so unsaved changes in other files are not counted.
- Files over 1 MB and binary files are skipped, and very large result sets are cut off.
- The search covers the folders open in the window, or the current file's folder if none are open.
- Definitions in other files come from Sublime's symbol index, so those files must be inside the project folders.
- Symbol kinds and qualified names are guessed from the declaration lines and can be wrong.
- Sublime Text has no custom sidebars, so the panel is a layout column.

## License

[MIT](LICENSE)
