# Open brand decisions

These are marked `TODO(brand)` in the code. Each one is a single value in `brand/tokens.json` or
`converter/template.py`, so changing it is quick once decided.

| Decision | Current setting | Where |
| --- | --- | --- |
| Print type sizes | Title 28 pt, H1 20, H2 15, H3 12, body 11 pt with 1.5 line spacing (proposed scale; the design system's sizes are for the web) | `tokens.json` → `styles` |
| Hyperlink colour | Teal `#00836B`, underlined | `template.py` → `_defaults` |
| Table banding | Header row red with white text; every second body row Stone light | `template.py` → `_table_style` |
| List indents | 6.35 mm per level, red square bullets | `template.py` → `LIST_INDENT_MM` |
| Backup fonts | Noto Sans, Noto Sans Symbols 2, Noto Sans Math for characters Karla and Work Sans lack | `tokens.json` → `fallback_fonts` |
| Logo | Red symbol on its own: 22 mm on the first page, 14 mm after | `tokens.json` → `logo` |
| Red/amber/green status labels | Old documents colour-code words like GREEN/AMBER; colour is currently dropped and the word kept | not yet built |
| Letters | Use the standard document layout; a letter layout (address block, signature) may be wanted | not yet built |
| Line spacing vs length | 1.5 line spacing makes dense documents much longer (a 46-page plan becomes about 119 pages) | `tokens.json` → `styles` |
