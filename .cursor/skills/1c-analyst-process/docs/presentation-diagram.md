# Presentation diagram — self-contained HTML + SVG

For a diagram shown to the customer or placed in a Word file. Working documents keep Mermaid.

## Before drawing

- Pick the one form that carries the point: lanes by role (who hands over to whom), steps in a row, branches with conditions, messages between systems over time, before/after side by side.
- At most 9 blocks and 12 arrows; more → an overview and a detail diagram.
- Every block is a separate idea, every arrow carries information. Remove what the reader understands without.
- One accent colour on one or two elements: the change or the bottleneck, not everything important.

## Layout rules

1. Lines go horizontally and vertically with rounded corners (radius 8); a straight line only between blocks on the same axis. No diagonals.
2. A line leaves and enters a block perpendicular to its side, at least 8 px from a corner. Several lines on one side get separate points, 12 px or more apart.
3. Lines do not overlap and do not pass behind a block that is not their end; move the blocks instead.
4. A line label is short, on an opaque background, 6–10 px away from the line and clear of the blocks.
5. Arrows are drawn before blocks. The legend, if needed, is a strip under the diagram.
6. In lanes every step belongs to one lane, every lane is labelled; order the steps so that the flow does not run back and forth.
7. Coordinates on a 4 px grid. Allow about 0.62 of the font size per Cyrillic character and 8 px of padding; wrap long names into two `<tspan>` lines. Font at least 12 px at 100 % scale.

## File

One `.html` file: inline `<svg>` with `viewBox`, `role="img"`, `<title>` and `<desc>`; system fonts; no scripts, no external links. Names of 1C objects as in the document. Skeleton with two lanes:

```html
<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Согласование заявки</title>
<style>
  body { margin: 24px; background: #fff; color: #2d3142; font-family: system-ui, "Segoe UI", sans-serif; }
  .scroll { overflow-x: auto; }
  svg { display: block; min-width: 720px; }
  text { fill: #2d3142; font-size: 13px; }
</style>
</head>
<body>
<h1>Согласование заявки</h1>
<div class="scroll">
<svg viewBox="0 0 720 232" width="720" role="img" aria-labelledby="flow-title flow-desc">
  <title id="flow-title">Согласование заявки</title>
  <desc id="flow-desc">Менеджер создаёт заявку, руководитель согласует, менеджер передаёт её на склад.</desc>
  <defs>
    <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
      <polygon points="0 0, 8 3, 0 6" fill="#6b7080"/>
    </marker>
  </defs>
  <!-- дорожки -->
  <g fill="none" stroke="#d5d7de">
    <rect x="16" y="16" width="688" height="100"/>
    <rect x="16" y="116" width="688" height="100"/>
  </g>
  <text x="28" y="70">Менеджер</text>
  <text x="28" y="170">Руководитель</text>
  <!-- линии раньше блоков -->
  <g fill="none" stroke="#6b7080" marker-end="url(#arrow)">
    <path d="M280 66 H352 Q360 66 360 74 V142"/>
    <path d="M440 166 H552 Q560 166 560 158 V92"/>
  </g>
  <rect x="456" y="140" width="88" height="18" fill="#fff"/>
  <text x="500" y="153" text-anchor="middle" style="font-size:12px">согласовано</text>
  <!-- блоки: у ключевого шага акцентная рамка -->
  <g fill="#fff" stroke="#2d3142">
    <rect x="136" y="42" width="144" height="48" rx="6"/>
    <rect x="296" y="142" width="144" height="48" rx="6" stroke="#bf4520" stroke-width="2"/>
    <rect x="488" y="42" width="144" height="48" rx="6"/>
  </g>
  <g text-anchor="middle">
    <text x="208" y="70">Создать заявку</text>
    <text x="368" y="170">Согласовать</text>
    <text x="560" y="70">Передать на склад</text>
  </g>
</svg>
</div>
</body>
</html>
```

## Check

Open the file in the available browser tool and look at the picture: clipped or overlapping text, a line through a block, a label far from its line, a crowded corner next to an empty one. Fix by rearranging blocks, then look again. No browser tool → say «схема визуально не проверена».

For Word take a PNG screenshot of the `<svg>` element at double scale, save it to `img/` of the case and insert it as an ordinary Markdown image; keep the `.html` as the source.
