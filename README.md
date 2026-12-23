# Symbol Panel

A GitHub-style symbols and references panel for Sublime Text 4. It lists the symbols of the current file and, for any symbol, its definition and its references across the project.

## Requirements

- Sublime Text 4 (build 4107 or later). Tested on build 4215 on macOS; Linux and Windows have not been tested.

## Installation

Once the package is listed on Package Control, run `Package Control: Install Package` from the Command Palette and pick `SymbolPanel`.

Until then, or to use the latest code, clone the repository into Sublime Text's `Packages` folder as `SymbolPanel`. `Preferences > Browse Packages…` opens that folder.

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
- `Symbol Panel: Toggle` in the Command Palette opens and closes it. No key is bound by default, see [Key binding](#key-binding).
- Closing it (`✕`, closing its tab, or toggling it) keeps it closed in that window until you toggle it on again.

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

Open `Preferences > Package Settings > SymbolPanel > Settings`, or `Preferences: SymbolPanel Settings` in the Command Palette. Add only the keys you want to override to the file on the right.

| Key | Default | Meaning |
| --- | --- | --- |
| `auto_open` | `true` | Open the panel automatically |
| `width` | `0.25` | Share of the window width, from 0.1 to 0.5 |
| `page_size` | `10` | Rows shown before `Show more`, and added by each click |
| `highlight_scope` | `"region.yellowish"` | Color scope used to highlight the symbol in the code |
| `exclude_folders` | `.git`, `node_modules`, `dist`, `build`, … | Folder names skipped by the search; your value replaces the whole list |

Sublime's `folder_exclude_patterns`, `file_exclude_patterns` and `binary_file_patterns` are respected too.

## Key binding

To toggle the panel with a key, open `Preferences > Package Settings > SymbolPanel > Key Bindings` and add a line to your file, for example:

```json
[
    { "keys": ["super+ctrl+o"], "command": "symbol_panel_toggle" }
]
```

On Windows and Linux, `ctrl+alt+o` is a possible choice.

## Updating

Package Control updates the package by itself. For a clone, run `git pull` in the `SymbolPanel` folder. If the panel does not refresh, restart Sublime Text.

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
