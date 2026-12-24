# Guard Scripts Specification

Enforces `.cursor/rules/pyside-ui-law.mdc` and `.cursor/rules/pyside-arch-law.mdc` without requiring git.

**Scripts (implement in W0 task card 002):**
- `scripts/check_ui_law.py`
- `scripts/check_arch_law.py`
- `docs/remediation/guards/baseline.json` — per-file violation counts (ratchet: counts may only decrease)

---

## CLI (both scripts)

```
python scripts/check_ui_law.py [--changed-only] [--fix] [--update-baseline] [PATH...]
python scripts/check_arch_law.py [--changed-only] [--update-baseline] [PATH...]
```

| Flag | Behavior |
|------|----------|
| (default) | Scan `pyside/app/**/*.py`; compare to baseline; exit **1** if any file count **increases** or new file has violations |
| `--changed-only` | Only files passed as PATH args; **fail only if counts increase vs baseline** (legacy debt OK) |
| `--fix` | UI script only: auto-fix safe rules (see below) |
| `--update-baseline` | Rewrite baseline from current scan (maintainer only, after intentional bulk migration) |

**Exit codes:** `0` = pass; `1` = new/increased violations; `2` = script error.

---

## UI rules (`check_ui_law.py`)

| ID | Rule | Detection | Auto-fix |
|----|------|-----------|----------|
| UI-F01 | Forbidden font-size literal | Regex `font-size:\s*(\d+)px` — value not in `{16,18,20,22,24,26}` | No |
| UI-F02 | Forbidden pt font | `font-size:\s*\d+pt` | No |
| UI-F03 | setPointSize in app code | AST: `Call` to `setPointSize` / `setFontPointSize` | No |
| UI-F04 | Global QSS stain | Regex on string passed to `setStyleSheet`: `^\s*QWidget\s*{`, `^\s*QLabel\s*{`, `^\s*\*\s*{` | No |
| UI-F05 | Fixed height + small box | `setFixedHeight(n)` where n≤32 on same class as QSS font-size ≥16 | No |
| UI-F06 | Hardcoded legacy font px | Literal sizes 12,13,14,15,17,19,23,28,30,40,42 in `font-size:` | No |
| UI-F07 | New theme module | New file matching `**/theme.py` outside allowlist | No |

**Allowlist for UI-F07 (until W3 migration completes):** existing 9 theme paths listed in `ui-tokens.md`.

**Output format (stdout):**
```
UI-F01 pyside/app/apps/english_learning/widgets/wordbook_panel.py:628 font-size:17px
```

---

## Architecture rules (`check_arch_law.py`)

| ID | Rule | Detection |
|----|------|-----------|
| AR-H01 | requests in widget tree | AST import `requests` in `pyside/app/apps/**` (exclude `**/api_client.py`, `**/workers.py`) |
| AR-H02 | urllib in widget tree | `urllib.request` in apps (exclude `global_observatory` during migration task 044) |
| AR-H03 | Hardcoded backend host | Regex `https?://127\.0\.0\.1`, `https?://localhost` outside `backend_http_base.py`, `main.py` launcher, `web_search` config |
| AR-H04 | New QThread in window file | AST: class inheriting `QThread` in `*_window.py` / `*_panel.py` (warn, baseline ratchet) |
| AR-H05 | Duplicate now_iso | Heuristic: `def now_iso` / `def _now_iso` outside `app/common/` |

---

## Baseline ratchet (`baseline.json`)

```json
{
  "version": 1,
  "updated": "2026-09-20",
  "ui": {
    "pyside/app/shell/main_window.py": { "UI-F01": 3, "UI-F04": 1 }
  },
  "arch": {
    "pyside/app/apps/tasks/work_system_window.py": { "AR-H02": 3 }
  }
}
```

**Pass condition:** For each scanned file, sum of violations per rule ≤ baseline entry. Missing file in baseline with 0 violations = OK. Missing baseline entry for file with violations = fail (forces initial `--update-baseline` once).

**Initial baseline:** Run full scan after scripts land; commit counts from audit (~694 UI-F01 hits across repo — store per-file not global).

---

## Test fixtures

`docs/remediation/guards/fixtures/` (create with scripts):

| File | Expect |
|------|--------|
| `bad_font_literal.py` | UI-F01 ×1 |
| `bad_global_qss.py` | UI-F04 ×1 |
| `bad_point_size.py` | UI-F03 ×1 |
| `good_tokens.py` | 0 violations |
| `bad_urllib_window.py` | AR-H02 ×1 |

Run: `python scripts/check_ui_law.py docs/remediation/guards/fixtures/bad_*.py` → exit 1.

---

## Cursor hook (`.cursor/hooks.json`)

Create at repo root when implementing W0-003:

```json
{
  "version": 1,
  "hooks": {
    "afterFileEdit": [
      {
        "command": "python scripts/check_ui_law.py --changed-only",
        "matcher": "pyside/**/*.py"
      }
    ]
  }
}
```

Optional: add `check_arch_law.py` for `pyside/app/apps/**/*.py`.

Hook stdout/stderr is shown to the agent — violations must be fixed before considering the edit done.

---

## Mapping to playbook

| Guard | Pattern |
|-------|---------|
| UI-F* | P2 Tokens, P3 Layout |
| AR-H01–H03 | P5 Backend reachability |
| AR-H04 | P9 Async build |
| AR-H05 | P8 Minimal change / dedupe |
