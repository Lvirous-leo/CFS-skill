# CFS Skills

Reusable Codex Skills managed in one repository. Each Skill lives in `skills/<skill-name>/` and must contain a valid `SKILL.md`.

## Skills

| Skill | Purpose | Path | Status |
|---|---|---|---|
| `finance-analysis-report` | Analyze supplied data files directly or use treasury MCP results. Report snapshot weighted interest rates and match cash to 7/15/30-day debt service by organization and currency. Supports Word templates. | [`skills/finance-analysis-report/`](skills/finance-analysis-report/) | Active |
| `cfs-treasury-report` | Generate and verify treasury Excel reports from CFS data, with template filling, currency conversion, weighted rates, subtotals, and pivot tables. | [`skills/cfs-treasury-report/`](skills/cfs-treasury-report/) | Active |
| `product-design-system` | Apply the Product visual system to websites, landing pages, dashboards, product UI, decks, email layouts, newsletters, and posters. | [`skills/product-design-system/`](skills/product-design-system/) | Active |
| `prd` | Create, update, or review Chinese enterprise PRDs with scoped changes, business-boundary checks, source reconciliation, and acceptance review while preserving established document styles. | [`skills/prd/`](skills/prd/) | Active |

## Install

Copy the required Skill directory into your Codex Skills directory. Install only the Skill subdirectory, not the whole management repository.

```bash
cp -R skills/finance-analysis-report "${CODEX_HOME:-$HOME/.codex}/skills/finance-analysis-report"
cp -R skills/cfs-treasury-report "${CODEX_HOME:-$HOME/.codex}/skills/cfs-treasury-report"
cp -R skills/product-design-system "${CODEX_HOME:-$HOME/.codex}/skills/product-design-system"
cp -R skills/prd "${CODEX_HOME:-$HOME/.codex}/skills/prd"
```

`cfs-treasury-report` requires Python 3.10+ and openpyxl 3.1+. Its [offline example](skills/cfs-treasury-report/references/engine-v2.md) uses synthetic data. Live queries require access to CFS MCP.

## Invoke

```text
$finance-analysis-report
$cfs-treasury-report
$product-design-system
$prd
```

## Validate

Run the Skill Creator validator against the selected Skill directory and run its unit tests:

```bash
python3 /path/to/skill-creator/scripts/quick_validate.py skills/finance-analysis-report
python3 /path/to/skill-creator/scripts/quick_validate.py skills/cfs-treasury-report
python3 /path/to/skill-creator/scripts/quick_validate.py skills/product-design-system
python3 /path/to/skill-creator/scripts/quick_validate.py skills/prd
python3 -m unittest discover -s skills/finance-analysis-report/tests -p 'test_*.py' -v
python3 -m unittest discover -s skills/cfs-treasury-report/tests -p 'test_*.py' -v
```

## Contribute

Use lowercase letters, digits, and hyphens for Skill directory names. Keep one Skill per `skills/<skill-name>/`, include `SKILL.md`, avoid unrelated documentation inside individual Skills, and validate before publishing.

## Migration note

`group-financing-analysis` was renamed to `finance-analysis-report` and moved from the repository root into the multi-Skill layout.
