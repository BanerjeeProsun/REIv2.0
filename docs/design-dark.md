# Rei Dual-Theme Design System (`docs/design-dark.md`)

**Status:** Frozen v1 Design Contract (`design/tokens.json`)  
**Owner:** Phase 0 (`lane/contract`)  
**Reconciles:** `design/DESIGN.md`, `CODEBASE_AUDIT.md §5–7`, `src/rei/ui/qml/Theme.qml`

---

## 1. Design Philosophy (Both Themes)

Rei's visual identity pairs a **sparse editorial layout** with **hardware gallery precision**:
- **Flat, zero-shadow elevation:** Drop shadows, elevation blurs, and ambient glows are strictly prohibited in both dark and light themes (`elevation.shadows = false`). Depth is communicated solely via surface contrast and `1px` hairline borders.
- **Hairline geometry:** Cards (`28px` radius), dialogs (`28px` radius), and option tiles (`20px` radius) use crisp `1px` borders; buttons, inputs, capsules, and segmented controls use full stadium pills (`height / 2`).
- **Editorial restraint:** Generous page margins (`48px` desktop, `980px` max page width, `760px` max chat width), quiet motion (`120ms` hover, `150ms` `OutCubic` page/dialog transitions, `90ms` exit), and a strictly controlled accent color.

### Light vs Dark Reconciliation Note
`design/DESIGN.md` contains the monochrome Paper (`#FFFFFF`) / Ash (`#F5F5F5`) / Obsidian (`#000000`) / Fog (`#BABABA`) reference, whereas `Theme.qml` (`CODEBASE_AUDIT.md §6`) implemented the dark *"Midnight hardware gallery"* palette (`#000000` / `#0E0E0E` / `#1D1D1F` / `#F5F5F7` / `#86868B` / `#2997FF`). `design/tokens.json` freezes **both** palettes under one unified token schema:
- **Dark (default):** Midnight hardware gallery (`#000000` canvas, `#0E0E0E` subdued, `#1D1D1F` surface, `#F5F5F7` primary ink, `#86868B` secondary, `#2997FF` tertiary accent, `#FF453A` error, `#333336` border, `#F5F5F7` primary button fill with `#1D1D1F` text).
- **Light:** Paper editorial gallery derived from `design/DESIGN.md` (`#FFFFFF` canvas/surface, `#F5F5F5` subdued, `#1D1D1F` primary ink, `#636366` secondary, `#0066CC` tertiary accent, `#D70015` error, `#D2D2D7` border, `#BABABA` keyline, `#000000` primary button fill with `#FFFFFF` text).

---

## 2. Color Palettes & WCAG AA Contrast Audit

All text/surface pairings in `design/tokens.json` are verified against **WCAG 2.1 AA** (`>= 4.5:1` for normal text, `>= 3.0:1` for large text).

### 2.1 Dark Palette (Default)

| Token | Value | Role |
|---|---|---|
| `neutral` / `canvas` | `#000000` | Root window canvas & stage |
| `subdued` | `#0E0E0E` | Chrome, segmented tracks, tooltips |
| `surface` | `#1D1D1F` | Cards, dialogs, user chat bubbles |
| `surfaceHover` | `#1F1F22` | Hovered card fill (tuned for `>= 4.5:1` AA on secondary text) |
| `primary` / `onSurface` | `#F5F5F7` | Primary copy, headings, active controls |
| `secondary` | `#86868B` | Subtitles, metadata, timestamps |
| `tertiary` | `#2997FF` | Accent links, ghost buttons |
| `focus` | `#0071E3` | `1px` keyboard focus ring (`2px` outset) |
| `border` | `#333336` | `1px` hairline card/dialog/track border |
| `borderStrong` | `#6E6E73` | Secondary outlined button & input border |
| `keyline` | `#282828` | TopBar bottom `1px` divider |
| `error` | `#FF453A` | Errors, high-risk `R3`/`R4` indicators, strict countdown |
| `buttonPrimaryFill` | `#F5F5F7` | Primary pill button fill |
| `buttonPrimaryText` | `#1D1D1F` | Primary pill button label |
| `buttonSecondaryFill` | `transparent` | Secondary pill button fill (`1px` `borderStrong` stroke) |
| `buttonSecondaryText` | `#F5F5F7` | Secondary pill button label |

**Dark Contrast Ratios (Verified):**
- `primary` (`#F5F5F7`) on `canvas` (`#000000`): **19.29:1** (AA/AAA)
- `primary` (`#F5F5F7`) on `subdued` (`#0E0E0E`): **17.73:1** (AA/AAA)
- `primary` (`#F5F5F7`) on `surface` (`#1D1D1F`): **15.46:1** (AA/AAA)
- `secondary` (`#86868B`) on `canvas` (`#000000`): **5.80:1** (AA)
- `secondary` (`#86868B`) on `subdued` (`#0E0E0E`): **5.33:1** (AA)
- `secondary` (`#86868B`) on `surface` (`#1D1D1F`): **4.65:1** (AA)
- `secondary` (`#86868B`) on `surfaceHover` (`#1F1F22`): **4.54:1** (AA)
- `tertiary` (`#2997FF`) on `canvas` / `subdued` / `surface`: **6.96:1** / **6.40:1** / **5.58:1** (AA)
- `error` (`#FF453A`) on `canvas` / `subdued` / `surface`: **6.16:1** / **5.67:1** / **4.94:1** (AA)
- `buttonPrimaryText` (`#1D1D1F`) on `buttonPrimaryFill` (`#F5F5F7`): **15.46:1** (AA/AAA)

*(Note: `Theme.qml`'s legacy `copperNew` `#B64400` yields `3.06:1` on `#1D1D1F` and is excluded from body/caption text tokens in v1 to preserve WCAG AA compliance.)*

### 2.2 Light Palette

| Token | Value | Role |
|---|---|---|
| `neutral` / `canvas` | `#FFFFFF` | Root Paper canvas & card surface |
| `subdued` | `#F5F5F5` | Ash bands, chrome, segmented tracks |
| `surface` | `#FFFFFF` | Cards, dialogs (`1px` `border` hairline separates from canvas) |
| `surfaceAlt` | `#F5F5F7` | Alternate filled surface / user bubble |
| `surfaceHover` | `#F2F2F4` | Hovered card fill |
| `primary` / `onSurface` | `#1D1D1F` | Primary copy, headings |
| `secondary` | `#636366` | Subtitles, metadata (chosen over `#BABABA` for AA compliance) |
| `tertiary` | `#0066CC` | Accent links, ghost buttons (chosen over `#0071E3` for AA on `#F5F5F5`) |
| `focus` | `#0071E3` | `1px` keyboard focus ring (`2px` outset) |
| `border` | `#D2D2D7` | `1px` hairline card/dialog/track border |
| `borderStrong` | `#8E8E93` | Secondary outlined button & input border |
| `keyline` | `#BABABA` | TopBar bottom `1px` divider (`DESIGN.md` Fog, non-text only) |
| `error` | `#D70015` | Errors, high-risk indicators |
| `buttonPrimaryFill` | `#000000` | Primary pill button fill (`DESIGN.md`) |
| `buttonPrimaryText` | `#FFFFFF` | Primary pill button label |
| `buttonSecondaryFill` | `transparent` | Secondary pill button fill (`1px` `borderStrong` stroke) |
| `buttonSecondaryText` | `#1D1D1F` | Secondary pill button label |

**Light Contrast Ratios (Verified):**
- `primary` (`#1D1D1F`) on `canvas` (`#FFFFFF`) / `subdued` (`#F5F5F5`) / `surfaceAlt` (`#F5F5F7`): **16.83:1** / **15.44:1** / **15.46:1** (AA/AAA)
- `secondary` (`#636366`) on `canvas` / `subdued` / `surfaceAlt` / `surfaceHover`: **5.99:1** / **5.49:1** / **5.50:1** / **5.36:1** (AA)
- `tertiary` (`#0066CC`) on `canvas` / `subdued` / `surfaceAlt`: **5.57:1** / **5.11:1** / **5.11:1** (AA)
- `error` (`#D70015`) on `canvas` / `subdued` / `surfaceAlt`: **5.38:1** / **4.94:1** / **4.94:1** (AA)
- `buttonPrimaryText` (`#FFFFFF`) on `buttonPrimaryFill` (`#000000`): **21.00:1** (AA/AAA)

---

## 3. Typography & Font Mapping

- **Never bundle proprietary SF Pro fonts.**
- On **Windows**, map SF Pro roles to native system variable fonts with bundled **Inter** fallback (`fontFamilyFallback: ["Inter"]`):
  - **Display (`>= 19px`):** `"Segoe UI Variable Display"`, fallback `"Inter"`
  - **Text (`< 19px`):** `"Segoe UI Variable Text"`, fallback `"Inter"`
  - **Monospace:** `"Cascadia Mono"`, fallback `"JetBrains Mono"`
- All 12 type roles (`utilityNav`, `caption`, `body`, `bodyStrong`, `sectionNav`, `reading`, `productLabel`, `featureStat`, `heroName`, `headline`, `display`, `displayLg`) plus `mono` are frozen in `design/tokens.json`.

---

## 4. Flutter `ThemeExtension` & `ThemeMode` Persistence

### 4.1 `ReiPalette` (`ThemeExtension<ReiPalette>`)
Flutter holds both palettes via a single immutable `ThemeExtension<ReiPalette>` exposing semantic fields (`neutral`, `canvas`, `subdued`, `surface`, `surfaceHover`, `primary`, `onSurface`, `secondary`, `tertiary`, `focus`, `border`, `borderStrong`, `keyline`, `error`, `buttonPrimaryFill`, `buttonPrimaryText`, `buttonSecondaryText`, `buttonSecondaryBorder`, `capsule`, `capsuleHover`, `fieldFill`, `fieldFillHover`, `hoverFill`, `scrim`, `navInactive`) with `static const dark = ReiPalette(...)` and `static const light = ReiPalette(...)` generated from `design/tokens.json`.

```dart
@immutable
class ReiPalette extends ThemeExtension<ReiPalette> {
  const ReiPalette({
    required this.neutral,
    required this.subdued,
    required this.surface,
    required this.surfaceHover,
    required this.primary,
    required this.onSurface,
    required this.secondary,
    required this.tertiary,
    required this.focus,
    required this.border,
    required this.borderStrong,
    required this.keyline,
    required this.error,
    required this.buttonPrimaryFill,
    required this.buttonPrimaryText,
    required this.buttonSecondaryText,
    required this.buttonSecondaryBorder,
    required this.capsule,
    required this.capsuleHover,
    required this.fieldFill,
    required this.fieldFillHover,
    required this.hoverFill,
    required this.scrim,
    required this.navInactive,
  });

  // ... static const dark and light matching design/tokens.json ...
  // copyWith(...) and lerp(...) interpolate Color.lerp(...) for smooth transitions.
}
```

Both `ThemeData.dark()` and `ThemeData.light()` must set:
- `splashFactory: NoSplash.splashFactory`
- `highlightColor: Colors.transparent`
- `cardTheme: CardThemeData(elevation: 0, ...)`
- `dialogTheme: DialogThemeData(elevation: 0, ...)`

### 4.2 `ThemeMode` Persistence
- Supported values: `"dark"` (default on first launch), `"light"`, `"system"` (follows OS `MediaQuery.platformBrightnessOf(context)`).
- Persisted locally via `shared_preferences` under key `"rei.theme_mode"` **and** synced with core via `settings.set` (`{"settings": {"theme_mode": "dark" | "light" | "system"}}`) / `settings.snapshot`.
- `MaterialApp.themeMode` maps `"dark" -> ThemeMode.dark`, `"light" -> ThemeMode.light`, `"system" -> ThemeMode.system`.
