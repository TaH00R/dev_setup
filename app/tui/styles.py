"""Workbench stylesheet. Colors come only from the semantic theme tokens."""

CSS = """
Screen { background: $background; color: $foreground; }
#header { height: 1; background: $raised; }
#header-host { width: 1fr; padding: 0 1; text-style: bold; }
#header-state { width: auto; max-width: 60%; padding: 0 1; color: $muted; }
#layout { height: 1fr; }
#navigation {
    width: 18; height: 1fr; background: $surface; border-right: solid $line;
    padding: 1 0; scrollbar-size-vertical: 1;
}
#navigation > ListItem { padding: 0 1; background: $surface; color: $muted; height: 1; }
#navigation > ListItem.-current { color: $accent; text-style: bold; }
#navigation > ListItem.-highlight { background: $selected; }
#navigation:focus > ListItem.-highlight { background: $cursor; color: $foreground; }
#navigation > ListItem.-group { margin-top: 1; }
#pages { width: 1fr; height: 1fr; }
#status {
    height: auto; max-height: 2; background: $surface; color: $muted; padding: 0 1;
}
#status.-error { color: $error; }
#too-small { display: none; height: 1fr; content-align: center middle; }
#keys { height: 1; background: $raised; color: $muted; padding: 0 1; link-style: none; }

.page { height: 1fr; padding: 1 1 0 1; }
.scroll { height: 1fr; scrollbar-size-vertical: 1; }
.title { text-style: bold; height: 1; margin-top: 1; color: $foreground; }
.first { margin-top: 0; }
.note { color: $muted; height: auto; }
.reason { color: $warning; height: auto; }
.gap { margin-top: 1; }
.hidden { display: none; }

.bar { height: auto; max-height: 3; }
.bar > * { margin-right: 1; }
.bar > Input { width: 2fr; }
.bar > Select { width: 1fr; }
.bar > Input:last-child, .bar > Select:last-child, .bar > Button:last-child { margin-right: 0; }
.actions { height: auto; margin-top: 1; }
.actions Button { margin-right: 1; }
.field { height: 1; }
.field > Label { width: 16; color: $muted; }
.field > Input, .field > Select { width: 1fr; }

Button, Button.-textual-compact {
    width: auto; min-width: 6; height: 1; border: none !important; padding: 0 1;
    background: $raised; color: $foreground; text-style: none;
}
Button:hover { background: $selected; }
Button.-primary { background: $raised; color: $accent; text-style: bold; }
Button.-warning { background: $raised; color: $warning; }
Button.-error { background: $raised; color: $error; }
Button:focus, Button.-primary:focus, Button.-textual-compact:focus {
    background: $accent; color: $background; text-style: bold;
}
Button.-warning:focus { background: $warning; color: $background; text-style: bold; }
Button.-error:focus { background: $error; color: $background; text-style: bold; }
Button:disabled, Button.-primary:disabled { color: $muted; background: $surface; text-opacity: 70%; }

Input, Input.-textual-compact {
    height: 1; border: none !important; padding: 0 1; background: $raised;
}
Input:focus { background: $cursor; }
Select > SelectCurrent, Select.-textual-compact > SelectCurrent {
    border: none !important; background: $raised; height: 1; padding: 0 1;
}
Select { height: 1; }
Select:focus > SelectCurrent { background: $cursor; }
Select > SelectOverlay { border: solid $accent; background: $raised; }
Checkbox { border: none; padding: 0; background: transparent; height: 1; }
Checkbox:focus { border: none; background: $cursor; }
Checkbox:focus > .toggle--label { background: $cursor; color: $foreground; }

DataTable {
    height: auto; max-height: 100%; background: $surface; scrollbar-size: 1 1;
}
DataTable:focus { background-tint: $foreground 0%; }
DataTable > .datatable--header { background: $raised; color: $muted; text-style: none; }
DataTable > .datatable--even-row, DataTable > .datatable--odd-row { background: $surface; }
DataTable > .datatable--hover { background: $surface; }
DataTable > .datatable--cursor { background: $selected; color: $foreground; text-style: none; }
DataTable:focus > .datatable--cursor { background: $cursor; color: $foreground; text-style: bold; }

.split { height: 1fr; margin-top: 1; }
.split > .main { width: 3fr; height: 1fr; }
.split > .detail {
    width: 2fr; height: 1fr; margin-left: 1; padding: 0 1; background: $surface;
    border-left: solid $line; scrollbar-size-vertical: 1;
}
.split > .main > DataTable { height: 1fr; }
.back { display: none; }
.columns { height: auto; }
.columns > .column { width: 1fr; height: auto; margin-right: 1; }
.columns > .column:last-child { margin-right: 0; }

Collapsible { background: transparent; border: none; padding: 0; margin-top: 1; }
CollapsibleTitle { padding: 0; background: transparent; color: $accent; }
CollapsibleTitle:focus { background: $cursor; color: $foreground; }
Collapsible > Contents { padding: 0 0 0 2; }

#recovery-notice { height: 1; background: $raised; margin-bottom: 1; }
#recovery-notice > Static { width: 1fr; color: $warning; padding: 0 1; text-style: bold; }
#summary, #recovery { height: auto; }
#managers, #starters, #suggested { max-height: 9; }
#explore-filters > Select { width: 1fr; }
#explore-filters > Button { width: 9; }
#toggle-filters { display: none; }
#explore-tools, #history-tools { height: auto; }
#details, #tool-heading { height: auto; }
#cart { max-height: 10; }
#operations { max-height: 8; }
#recovery-table { max-height: 6; }
#logs, #support-details { height: 1fr; min-height: 6; border: none; background: $background; padding: 0; }
#queue-side > #logs { margin-top: 0; }
#profiles .split > .main { width: 32; }
#presets .split > .main { width: 2fr; }
#presets .split > .detail { width: 3fr; }
#profile-items { height: auto; max-height: 14; }
#runtime-versions { max-height: 10; }

/* Medium: keep both panes, tighten navigation. */
Screen.-medium #navigation { width: 15; }
Screen.-medium .split > .main { width: 1fr; }
Screen.-medium .split > .detail { width: 1fr; }

/* Narrow: one pane at a time; Enter opens details and Escape returns. */
Screen.-narrow #navigation, Screen.-tiny #navigation { width: 14; padding: 0; }
Screen.-narrow .split > .detail, Screen.-tiny .split > .detail { display: none; }
Screen.-narrow .split > .main, Screen.-tiny .split > .main { width: 1fr; }
Screen.-narrow .-detail .split > .main, Screen.-tiny .-detail .split > .main { display: none; }
Screen.-narrow .-detail .split > .detail, Screen.-tiny .-detail .split > .detail {
    display: block; width: 1fr; margin-left: 0; border-left: none;
}
Screen.-narrow .-detail .browse-only, Screen.-tiny .-detail .browse-only { display: none; }
Screen.-narrow .back, Screen.-tiny .back { display: block; }
Screen.-narrow #toggle-filters, Screen.-tiny #toggle-filters { display: block; }
Screen.-narrow #explore-filters, Screen.-tiny #explore-filters {
    display: none; height: 5; layout: vertical;
}
Screen.-narrow #explore-filters.-open, Screen.-tiny #explore-filters.-open { display: block; }
Screen.-tiny .columns, #dashboard.-stack .columns, Screen.-narrow #runtimes .columns, Screen.-narrow #settings .columns {
    layout: vertical;
}
Screen.-tiny .column, #dashboard.-stack .column, Screen.-narrow #runtimes .column, Screen.-narrow #settings .column {
    width: 1fr; margin-right: 0;
}
Screen.-tiny #navigation { display: none; }
Screen.-tiny #header-state { display: none; }
Screen.-micro #layout, Screen.-micro #status { display: none; }
Screen.-micro #too-small { display: block; }
Screen.-short .page { padding: 0 1; }
Screen.-short .title { margin-top: 0; }
Screen.-short .gap { margin-top: 0; }
Screen.-short .split { margin-top: 0; }
Screen.-short #navigation { padding: 0; }
Screen.-short #navigation > ListItem.-group { margin-top: 0; }

/* ASCII fallback for terminals or fonts without box drawing. */
Screen.-ascii #navigation { border-right: ascii $line; }
Screen.-ascii .split > .detail { border-left: ascii $line; }
Screen.-ascii Select > SelectOverlay { border: ascii $accent; }

.dialog { align: center middle; background: $background 60%; }
.dialog > Vertical {
    width: 94%; max-width: 104; height: auto; max-height: 96%;
    background: $surface; border: solid $accent; padding: 0 1;
}
Screen.-ascii.dialog > Vertical { border: ascii $accent; }
.dialog .dialog-title { text-style: bold; color: $accent; height: 1; }
.dialog .actions { margin-top: 1; }
Review > Vertical { height: 96%; }
Review.-danger > Vertical { border: solid $error; }
Review.-danger .dialog-title { color: $error; }
Screen.-ascii.-danger > Vertical { border: ascii $error; }
Review TextArea { height: 1fr; min-height: 1; border: none; padding: 0; background: $surface; }
Review Checkbox { margin-top: 1; }
Screen.-short.dialog .actions, Screen.-short.dialog Checkbox { margin-top: 0; }
Form SelectionList { height: auto; max-height: 14; border: none; background: $raised; }
Form .field { margin-top: 1; }
Form #form-error { color: $error; height: auto; }
Help VerticalScroll { height: 1fr; }
Help > Vertical { height: 90%; }
"""
