<!--
Copyright 2026 Tabsdata Inc.
-->

# env

`tdd env set|unset|show`: the variables tdd manages in the calling shell -- the descriptor
crypto key, the 1Password secrets, tabsdata's `TD_*` settings and the Python index variables.

- `set --crypto` and `set --secrets` read 1Password through **one** `tdd _1p fetch` and eval its
  export lines here (in PowerShell, parse them). `--crypto` passes `--crypto=VAULT` and any
  `--item`/`--field` (defaults `1p:Employee`, and `_1p`'s own `DevSecrets`,
  `TD_BACKENDS_CRYPTO_KEY`); it is skipped when `_TDD_CRYPTO_KEY` is already set unless
  `--force` -- or `--value KEY` sets the variable verbatim, at least `CRYPTO_KEY_MIN_LEN`
  characters (common-core's `secrets`), no 1Password and no `--force` dance. `--secrets` passes
  `--secrets=VAULT` (default `1p:dev_xp`); the lines include `_TDD_SYSTEMS`, the prefix list
  `unset --secrets` reads back. An item of that vault titled `_*` is ignored -- everything swept
  becomes a variable in this shell, and that is how an item says it is somebody's note rather
  than a system's config. Until 2026-09-28 these were two `system` verbs (`crypto-key`,
  `secrets`), two child processes in the `systems` env; see the `_1p` design doc.
- `set --pypi-uv-publish` is the third 1Password selection, in the same one fetch: `_1p fetch
  --pypi-uv-publish=VAULT` (default the crypto key's vault, `1p:Employee`) reads the fields
  `PYPI_USERNAME` and `PYPI_PASSWORD` of `DevSecrets` and prints them as
  `UV_PUBLISH_USERNAME`/`UV_PUBLISH_PASSWORD`, the names `uv publish` reads -- the rename
  lives in `_1p`, so this half only applies lines. Unlike `--crypto` it is fetched every time:
  nothing else in tdd needs the variables, so there is no "already set" to save a trip for.
  `unset --pypi-uv-publish` removes both; `show` lists them in the PyPi group, the password
  masked by name.
- `--vault` takes the aliases `@dev` (`1p:dev_xp`) and `@admin` (`1p:dev_admin_cloud`, the cloud
  admin systems' items: `set --secrets --vault @admin` feeds their create). `_1p` holds what each
  stands for and resolves it; this half only accepts the two names and passes them on, so the
  mapping is in one place (a test holds the names in step). In PowerShell an alias must be
  quoted -- a bare `@admin` is splatting and arrives empty -- and the error says so. An alias is
  never a default: `--secrets` alone still reads `1p:dev_xp`.
- `--vault` is one form for every selection, the provider ref `1p:NAME`, and the defaults are **literals**:
  no `ONE_PASSWORD_*` variable decides which vault a key comes from. `_1p fetch` takes the ref
  as it is, for both.
- A secret on a command line is masked wherever tdd echoes one back: `_tdd_mask_argv` (common.sh)
  blanks the value of `--value`/`--password`/`--secret`/`--token`/`--key` in the failure log's
  `command:` line and in `tdd`'s `resolved:` line. `--py-idx URL` sets `UV_INDEX`/`PIP_EXTRA_INDEX_URL` plus
  `UV_INDEX_STRATEGY=unsafe-best-match`; `--py-default-idx URL` sets `UV_DEFAULT_INDEX`/`PIP_INDEX_URL`.
- `set --sys NAME` / `--domain NAME` (repeatable) apply `tdd system|domain info --sys|--domain
  NAME --format export --prefix PREFIX`, PREFIX being NAME uppercased: a descriptor's meta as
  `<PREFIX>__<KEY>`, the same namespace `--secrets` fills. They run after the 1Password fetch,
  so `set --crypto --sys pg` has the key the descriptor needs. Both halves ask for the POSIX
  form (the default `--platform`): PowerShell parses those lines as it does `_1p fetch`'s rather
  than running `$env:` lines through `Invoke-Expression`. A NAME is refused, before anything
  runs, unless it is letters, digits and `_` not starting with a digit, and `ALL` (info's
  batch form) is refused too. `unset --sys|--domain NAME` removes every `<PREFIX>__*` variable
  without reading the descriptor. Rejected: `info --format unset` -- it needs the crypto key
  and a descriptor that still exists, and the variables outlive both.
- `set --anthropic [SYS]` / `--openai [SYS]` export one variable each, `ANTHROPIC__API_KEY` and
  `OPENAI__API_KEY`: the API key of system SYS, which defaults to the type's own name (what
  `system create --type anthropic` calls it). They run `tdd system info --sys SYS --format export
  --prefix ANTHROPIC --key API_KEY` -- `--key` was added to `info` for this, since a descriptor
  holds more than the key (`SYSTEM_KIND`) and filtering export lines in two shells means parsing
  quoting twice. The variable is named after the provider, not after SYS as `--sys` would, so
  whatever reads the key needs one name. The value is optional, so only a following argument
  that is not an option is taken as SYS; `--anthropic=` is refused. **The crypto key is fetched
  when the shell has none**: the descriptor cannot be read without it, so the option turns
  `--crypto` on for that call -- same vault, `--item`, `--field` and one `_1p fetch` -- and with
  the key already set nothing goes to 1Password. `unset --anthropic|--openai` removes the
  variable (a SYS after it is accepted and ignored; both are part of `--all`), and `show` lists
  the two among Secrets while set. Rejected: checking SYS's type -- a typesafe system has an
  `API_KEY` too, but which system to read is what the option's value says.
- `unset --td` clears every `TD_*` variable -- tabsdata's own; none of tdd's are `TD_`.
  `--vars PREFIX` clears by prefix but never `TDD_DIR`, which `tdd` itself needs.
- **Selections combine**: `set --crypto --secrets --py-idx URL` is one call, and `unset` the
  same, so a shell is furnished or cleared in one line. `unset --all` is every selection that
  takes no value -- all but `--vars`, `--sys` and `--domain`, which have no name to default to -- and does not warn
  that `_TDD_SYSTEMS` is unset: it asked for whatever is there. Nothing reaches disk -- both fetches are
  `--format export` output eval'd here.
- `unset --py-idx` also clears the legacy `UV_EXTRA_INDEX_URL`, and `--py-default-idx` the legacy
  `UV_INDEX_URL`, so a shell that predates the rename does not keep a stale index alive;
  `--vars PREFIX` is repeatable.
- `config` (`--show`/`--default`/`--create [--force]`) comes from the shared layer, over the
  per-action defaults `tdd_defaults_env` declares -- including the two vault literals, so the
  vault a key comes from is a line in `env.toml` and never an environment variable.
- `tdd-source` loads `$TDD_DIR/tdd-source.sh` again in this shell. It is the one shell file an
  editable install does not link to the checkout -- `tdd-install` generates it -- so a reinstall
  leaves the copy an open shell already loaded, and this is how that shell catches up without a
  new terminal. The greeting the file prints on a first source is suppressed on the way through
  (`_TDD_RESOURCING`): two announcements of one thing, and in `--format json` a line that is not
  JSON.
- `show --group all|td|pypi|secrets` prints one group instead of all three (default `all`, and
  a default like any other, so `[options.show] group` sets it).
- `show` lists three sorted groups -- TD (`^TD*` plus `_TDD_CRYPTO_KEY`, and `_TDD_SYSTEMS`
  while set), PyPi, Secrets -- `- NAME` when unset; values whose name says
  PASSWORD/SECRET/TOKEN/KEY/PASS/_PAT/_PEM/PEM_ are masked unless `--reveal`, in every group (the
  TD one holds `TD_BACKENDS_CRYPTO_KEY`). A PEM earns its place there twice over: a private key
  or a pinned certificate is a credential, and either way it is unreadable in a listing.

## Index markers

`--py-idx` and `--py-default-idx` take `@dev` (`https://d3mm0r95u5i3hf.cloudfront.net/simple/`),
`@dev:NAME` (`.../NAME/`, the namespace `tdd pypi push --lane staging --at NAME` publishes),
`@local[::PORT][:NAME]` (`http://localhost:PORT/NAME/`, `tdd pypi serve [--port PORT] [--at
NAME]` on this machine, PORT 8000 and NAME `simple` when left out) and `@prod`
(`https://pypi.tabsdata.com/simple/`) as well as a URL. A NAME push would refuse is refused here
too, and so is a NAME or PORT written empty (`@dev:`, `@local::`). Resolved by
`_tdd_resolve_index` in the shared layer so every option that takes an index URL takes them --
the smoke scripts' `--uv-index` does the same from their own engine, and a test holds the two
definitions in step. An unknown `@marker` is refused rather than exported: passed on, it would
reach uv or pip as a URL and fail in a message about a package, not about the option that set it.

The resolver sets `_TDD_INDEX_RESOLVED` rather than printing the value, because in
`--format json` an error event goes to stdout and a `$(...)` around a printing helper would
capture the event instead of the value.

**In PowerShell a marker must be quoted.** `--py-idx @dev` typed bare is splatting syntax: it
expands an undefined `$dev` and arrives as no argument at all, so the value is empty and nothing
warns. An empty value is therefore refused in both halves, and the PowerShell one says why and
shows `--py-idx '@dev'`.

## The PowerShell twin

`scripts/powershell/env.ps1` is the same command; two things differ in kind.

- **`export NAME=VALUE` lines are parsed, not evaluated.** `tdd-exe system ... --format export`
  prints shell syntax, which PowerShell cannot `eval` -- and would not want to: handing vault
  text to a parser is how a value becomes code. The lines are matched against
  `^export ([A-Za-z_][A-Za-z0-9_]*)=(.*)$` and the value is unquoted by a POSIX quote scanner, so
  a multi-line certificate survives the way `eval` handles it for free here.
- **Listings sort with the ordinal comparer**, not the culture's, which ignores `_` and filed
  `_TDD_SYSTEMS` among the `TD_` names. Ordinal is `LC_ALL=C sort`, which is what this half
  gets from `sort` and what makes the two agree on any machine.

`Remove-Item Env:\NAME` is the only real removal: `[Environment]::SetEnvironmentVariable($name,
$null)` converts the `$null` to an empty string on the way to a `[string]` parameter and leaves
the variable set.