# sigma-review

[![CI](https://github.com/azimkhanrazdva/sigma-review/actions/workflows/ci.yml/badge.svg)](https://github.com/azimkhanrazdva/sigma-review/actions/workflows/ci.yml)

A GitHub Action that reviews pull requests with [Sigma](https://github.com/SigmaHQ/sigma) rules. A diff shows which lines
changed. This shows what the change does:

- **What the rules no longer catch**, with an example event ([sigma-shift](https://github.com/azimkhanrazdva/sigma-shift))
- **New exclusions that an attacker can use**, for example by renaming a file ([sigma-holes](https://github.com/azimkhanrazdva/sigma-holes))
- **Rules that repeat other rules**, so that one event raises two alerts ([sigma-overlap](https://github.com/azimkhanrazdva/sigma-overlap))

It needs no SIEM, no logs, no secrets and only the right to read the repository, unless you want the report as a comment. [Кратко по-русски](#кратко-по-русски)

## Use it

`.github/workflows/sigma-review.yml`:

```yaml
name: Sigma review
on:
  pull_request:
    paths: ["rules/**"]

permissions:
  contents: read

jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0        # the old version of the rules is needed too
      - uses: azimkhanrazdva/sigma-review@v0.2.0
        with:
          rules: rules
          fail-on: lost
```

The report appears in the summary of the job. To see it in the pull request too, add `comment: true` and allow it:

```yaml
permissions:
  contents: read
  pull-requests: write
```

It stays one comment: the next push updates it. If nothing was ever found, there is no comment. GitHub gives pull requests
from forks no right to write, so there the report stays in the summary, and the job does not fail because of it. This
[pull request](https://github.com/azimkhanrazdva/sigma-review-demo/pull/1) shows such a comment.

| Input | Meaning | Default |
|---|---|---|
| `rules` | folder with the rules | `rules` |
| `base` | commit or branch to compare with | the base of the pull request, or the commit before the push |
| `fail-on` | what makes the job fail: `lost`, `holes`, `repeats`, with commas between, or `none` | `lost` |
| `comment` | `true` writes the report into the pull request | `false` |
| `token` | token for the comment | the token of the job |

| Output | Meaning |
|---|---|
| `report` | path of the report in Markdown |
| `found` | `true` if any check found something, whatever `fail-on` says |

## What a report looks like

Somebody adds an exclusion for an updater, drops `excel.exe` from the list by mistake, and adds a second rule for certutil
([before](examples/before), [after](examples/after)):

> | Check | Result |
> |---|---|
> | What the rules no longer catch | **look at this** |
> | New exclusions that an attacker can use | **look at this** |
> | Rules that repeat other rules | **look at this** |
>
> **Office starts a shell** loses events
>
> | Caught | Example event | Why |
> |---|---|---|
> | no longer | Image = `C:\cmd.exe`<br>ParentImage = `C:\excel.exe` | no longer looked for: ParentImage endswith '\\excel.exe' |
>
> | Rule | Line | Exclusion | Why | What to do |
> |---|---|---|---|---|
> | Office starts a shell | 15 | `CommandLine\|contains: ContosoUpdater` | looks for text that the attacker writes | compare the program's full path instead |
>
> | Rule | Is inside |
> |---|---|
> | Certutil downloads from the web (medium) | Certutil downloads a file (medium) |

(shortened)

## Without GitHub

```bash
git clone https://github.com/azimkhanrazdva/sigma-review
pip install -r sigma-review/requirements.txt
python sigma-review/review.py --base main --rules rules      # in your repository
```

## Good to know

- Only what the branch changed is reported. Old exclusions and changes on the main branch in the meantime are not.
- A loss can be intended. Then read the example, and merge with `fail-on: none` or without making the check required.
- The three tools are installed from fixed versions, see [requirements.txt](requirements.txt).
- It checks the logic of rules. Whether the syntax follows the Sigma standard is a task for `sigma check` of sigma-cli.

## Кратко по-русски

GitHub Action для репозиториев с Sigma-правилами. В каждом pull request показывает, какие события правило перестало ловить (с
примером события), какие новые исключения может использовать атакующий и какие правила повторяют уже существующие. Не нужны ни
SIEM, ни логи, ни секреты, достаточно права на чтение репозитория. Отчёт появляется в сводке задания, а с `comment: true` ещё и
одним обновляемым комментарием в pull request. Вход `fail-on` задаёт, что должно останавливать слияние.

## Development

```bash
pip install -r requirements.txt mypy pytest ruff
pytest && ruff check . && ruff format --check . && mypy
```

Apache-2.0
