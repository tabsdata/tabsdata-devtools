#
# Copyright 2026 Tabsdata Inc.
#

import sys

import pytest
from tabsdata_dev import shell


def test_scripts_dir_exists_and_holds_command_files():
    found = sorted(p.name for p in shell.scripts_dir().glob("*.sh"))
    assert found, "no shell command files were installed"
    assert "_tdd-env.sh" in found


def test_the_shells_env_answers_for_those_that_cannot_import_this_package():
    """tdd-install and both loaders ask `python -m tabsdata_dev.shell` instead
    of running code passed with -c: the loader templates as JSON, and where
    each family's commands are."""
    import json
    import subprocess
    import sys

    def ask(*words: str) -> str:
        done = subprocess.run(
            [sys.executable, "-m", "tabsdata_dev.shell", *words],
            check=False,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout

    loaders = json.loads(ask("loaders"))
    for family in shell.FAMILIES:
        assert loaders[family] == [
            shell.INSTALLED[family],
            shell.source_template(family),
        ]
        assert ask("scripts-folder", family).strip() == str(shell.scripts_dir(family))
    # and the loaders no longer carry Python of their own to run
    for name in shell.TEMPLATES.values():
        assert (
            "from tabsdata_dev.shell import" not in (shell._root() / name).read_text()
        )


def _registered(text: str) -> list[str]:
    """Names passed to tdd_fn_register."""
    names = []
    for line in text.splitlines():
        if not line.startswith("tdd_fn_register "):
            continue
        words = [w for w in line.split()[1:] if not w.startswith("--")]
        names.append(words[0])
    return names


COMMON = "common.sh"


def _command_files():
    return [p for p in shell.scripts_dir().glob("*.sh") if p.name != COMMON]


def test_every_command_file_sources_common_sh():
    for path in _command_files():
        assert '. "${_TDD_COMMON_SH' in path.read_text(), (
            f"{path.name} does not source common.sh"
        )


def test_every_command_file_registers_and_defines_a_matching_function():
    for path in _command_files():
        text = path.read_text()
        registered = _registered(text)
        assert registered, f"{path.name} registers no command"
        for name in registered:
            assert f"tddfn_{name}()" in text, (
                f"{path.name} registers {name} but defines no tddfn_{name}"
            )


def test_template_carries_the_placeholder():
    assert "__TDD_DIR__" in shell.source_template()


def _bin_reqs(path):
    return [
        line.split("#", 1)[0].strip()
        for line in path.read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]


def test_every_bin_reqs_file_sits_beside_its_script():
    for reqs in shell.scripts_dir().glob("*.bin-reqs.txt"):
        stem = reqs.name[: -len(".bin-reqs.txt")]
        assert (reqs.parent / f"{stem}.sh").is_file(), f"{reqs.name} has no {stem}.sh"


def test_summaries_avoid_the_registry_delimiter():
    # tddsrc.sh keeps the registry as `name|summary|kind` lines; a `|` inside a
    # summary silently truncates it in every listing.
    for path in _command_files():
        for line in path.read_text().splitlines():
            if line.startswith("tdd_fn_register "):
                assert "|" not in line, f"{path.name}: {line}"


def test_env_group_routes_activate_and_deactivate():
    text = (shell.scripts_dir() / "_tdd-env.sh").read_text()
    assert "tdd_fn_register _tdd-env " in text
    assert "activate)" in text and "deactivate)" in text
    assert "--toolset" in text


def test_every_command_uses_the_shared_helpers():
    # docs/command-cli-guidelines.md: --help, --verbose, --format, exit 0/1,
    # the event model and a failure log. common.sh is how a command gets all
    # of that at once; a command that prints on its own has almost certainly
    # dropped one.
    helpers = (
        "_tdd_cmd_reset",
        "_tdd_common_opt",
        "_tdd_cmd_check",
        "_tdd_error",
        "_tdd_ok",
    )
    for path in _command_files():
        text = path.read_text()
        for helper in helpers:
            assert helper in text, f"{path.name} does not call {helper}"
        assert "_tdd_help_text <<'HELP'" in text, f"{path.name} has no help text"
        assert "cat <<" not in text, f"{path.name} prints help on its own"
        assert "exit " not in text, (
            f"{path.name} calls exit; a sourced function must return"
        )
        # printf is fine inside $(...) helpers that return a value; echo at
        # statement level is a message that bypassed the renderer.
        assert "\n    echo " not in text, (
            f"{path.name} echoes instead of emitting an event"
        )


def test_every_command_returns_only_0_or_1():
    import re

    for path in _command_files():
        codes = set(re.findall(r"\breturn\s+(\d+)", path.read_text()))
        assert codes <= {"0", "1"}, f"{path.name} returns {sorted(codes)}"


def test_common_sh_defines_the_event_api_and_colours():
    text = (shell.scripts_dir() / COMMON).read_text()
    for fn in (
        "_tdd_ok",
        "_tdd_error",
        "_tdd_warn",
        "_tdd_info",
        "_tdd_debug",
        "_tdd_emit",
        "_tdd_color",
    ):
        assert f"{fn}()" in text, f"common.sh lacks {fn}"
    for kind, code in (("ok", "32"), ("error", "31"), ("warn", "33"), ("debug", "37")):
        assert f"{kind}) printf '\\033[{code}m'" in text, f"{kind} is not colour {code}"
    # and the paints a command uses inside its own message, the same three the
    # Python half keeps in render.PAINTS
    for paint, code in (("green", "32"), ("blue", "38;5;33"), ("white", "37")):
        assert f"{paint}) printf '\\033[{code}m'" in text, f"{paint} is not {code}"


def test_common_sh_declares_jq_for_every_command():
    # common.sh builds every JSON line with jq, so jq is a requirement of all
    # shell commands -- declared once, beside common.sh.
    assert "jq -cn" in (shell.scripts_dir() / COMMON).read_text()
    assert "jq" in _bin_reqs(shell.scripts_dir() / "common.bin-reqs.txt")


def test_no_two_command_files_define_the_same_function():
    # Every command file is sourced into one shell, so a helper name defined
    # twice is silently the last one loaded -- `tdd env --help` once printed
    # _tdd-env's help this way, and a `_tdd_help` in common.sh once replaced the
    # loader's own.
    import re

    sources = {p.name: p.read_text() for p in _command_files()}
    sources[COMMON] = (shell.scripts_dir() / COMMON).read_text()
    sources["tddsrc.sh"] = (
        shell.source_template()
    )  # the loader shares the namespace too
    owners: dict[str, str] = {}
    for name, text in sorted(sources.items()):
        for fn in re.findall(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)", text, re.MULTILINE):
            assert fn not in owners, (
                f"{fn}() is defined in both {owners[fn]} and {name}"
            )
            owners[fn] = name


def _render_help(resource_folder, declaration: str) -> list[str]:
    """The help common.sh lays out from the declaration file named."""
    import os
    import subprocess

    done = subprocess.run(
        [
            "bash",
            resource_folder / "render_help.sh",
            shell.scripts_dir() / COMMON,
        ],
        check=False,
        input=(resource_folder / declaration).read_text(),
        capture_output=True,
        text=True,
        env={**os.environ, "COLUMNS": "80"},
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def test_help_renders_in_the_argparse_layout(resource_folder):
    # The shell helps must read like the Python ones: usage, description,
    # tables with the help at column 24 and wrapped, common options first.
    lines = _render_help(resource_folder, "help-full.txt")
    assert lines[0] == "usage: tdd x sub [--name NAME]"
    assert lines[1:3] == ["", "Does a thing."]
    o = lines.index("options:")
    assert lines.index("commands:") < o
    assert lines[o + 1] == "  --help, -h            show this help message and exit"
    assert lines[o + 2] == "  --verbose, -v         show debug events too"
    assert lines[o + 3] == (
        "  --format {json,view}  json is JSON Lines, one event per line (default: view)"
    )
    assert lines[o + 4].startswith("  --name NAME           who; word")
    assert lines[o + 5].startswith(" " * 24 + "word")
    i = lines.index("  --a-very-long-option-name VALUE")
    assert lines[i + 1] == " " * 24 + "goes on its own line"
    assert lines[-1] == "example: tdd x sub"
    assert max(len(line) for line in lines) <= 78


def test_help_adds_the_options_section_when_the_declaration_has_none(
    resource_folder,
):
    lines = _render_help(resource_folder, "help-bare.txt")
    assert lines == [
        "usage: tdd y [-h]",
        "",
        "Does.",
        "",
        "options:",
        "  --help, -h            show this help message and exit",
        "  --verbose, -v         show debug events too",
        "  --format {json,view}  json is JSON Lines, one event per line (default: view)",
    ]


def test_common_sh_declares_awk_for_the_help_layout():
    assert "awk" in _bin_reqs(shell.scripts_dir() / "common.bin-reqs.txt")


def test_venv_exports_tdd_venv_for_the_launchers():
    # tdk/tdkserver (common.core.managedvenv) read the active venv from
    # _TDD_VENV; the shell side must publish exactly that name.
    # _TDD_VENV_ACTIVATED goes with it, set and cleared together: a
    # _TDD_VENV that differs from it was set by hand and beats the shell's venv.
    text = (shell.scripts_dir() / "venv.sh").read_text()
    assert '_TDD_VENV="$_tdd_name"' in text
    assert '_TDD_VENV_ACTIVATED="$_tdd_name"' in text
    assert '_TDD_VENV_ACTIVATED="$_tdd_aname"' in text
    assert text.count("export _TDD_VENV _TDD_VENV_ACTIVATED") == 2
    assert "unset _TDD_VENV _TDD_VENV_ACTIVATED _TDD_VENV_PS1" in text
    ps1 = (shell.scripts_dir("powershell") / "venv.ps1").read_text()
    sets = ps1.count("$env:_TDD_VENV = ")
    assert sets == ps1.count("$env:_TDD_VENV_ACTIVATED = ") == 3


def test_venv_hands_everything_but_the_shell_to_the_python_half():
    """`tdd venv` builds, lists, deletes and describes venvs, and migrates their
    markers, through `tdd _venv` -- once, in Python -- in both families; what
    stays in the shell is entering and leaving one, adopting and refusing, the
    prompt. Neither family writes, probes or removes a venv itself any more."""
    sh = (shell.scripts_dir() / "venv.sh").read_text()
    ps1 = (shell.scripts_dir("powershell") / "venv.ps1").read_text()
    assert 'tdd-exe _venv "$@" --format json' in sh
    assert "tdd-exe @call" in ps1 and "$call = @('_venv')" in ps1
    for sub in ("create", "delete", "list", "info", "migrate"):
        assert f"_tdd_venv_py {sub}" in sh or f"_venv {sub}" in sh, sub
        assert f"'{sub}'" in ps1, sub
    for gone in (
        "_tdd_venv_write_marker",
        "_tdd_venv_probe",
        "_tdd_venv_remove",
        "_tdd_venv_manager_version",
        # the builds themselves: sh, then PowerShell
        'uv venv "$@"',
        '-m venv "$_tdd_dir"',
        "conda create -y",
        "& uv @uvArgs",
        "-m venv $dir",
        "& conda create",
    ):
        assert gone not in sh, f"venv.sh still has {gone}"
        assert gone not in ps1, f"venv.ps1 still has {gone}"
    # the shell tells _venv which venv it stands in: delete refuses it, list marks it
    delete = sh.split("_tdd_venv_delete() {", 1)[1].split("\n}\n", 1)[0]
    assert 'set -- --active "${_TDD_VENV:-}"' in delete
    assert '_tdd_venv_py list --active "${_TDD_VENV:-}"' in sh
    assert '"delete|--all|false"' in sh


def test_venv_adopts_a_managed_venv_active_without_the_record():
    # The twin of common.core.managedvenv.adopted(): a venv under
    # managed-venvs/<type>/<name> whose marker agrees is ours however it was
    # entered; every subcommand adopts it before doing anything else.
    text = (shell.scripts_dir() / "venv.sh").read_text()
    assert "_tdd_venv_adopt() {" in text
    assert '[ "$_tdd_current" = "$_tdd_adir" ] || return 0' in text
    assert (
        '[ "$(_tdd_venv_manager_of "$_tdd_aname")" = "$_tdd_atype" ] || return 0'
        in text
    )
    for sub in ("create", "activate", "deactivate", "delete", "list"):
        body = text.split(f"_tdd_venv_{sub}() {{", 1)[1].split("\n}\n", 1)[0]
        assert "_tdd_venv_adopt" in body, sub
        # the markers are migrated (by _venv) before anything reads one
        assert body.index("_tdd_venv_migrate") < body.index("_tdd_venv_adopt"), sub


def test_venv_create_relocatable_is_opt_in_and_the_prompt_says_so():
    text = (shell.scripts_dir() / "venv.sh").read_text()
    assert '"create|--relocatable|false"' in text
    body = text.split("_tdd_venv_create() {", 1)[1].split("\n}\n", 1)[0]
    assert "_tdd_reloc=false" in body and "--relocatable)" in body
    assert '[ "$_tdd_reloc" = true ] && set -- "$@" --relocatable' in body
    # the active venv is left before _venv removes it (--force), and nothing
    # is built before the foreign check
    assert body.index("_tdd_venv_foreign_check") < body.index("_tdd_venv_py create")
    assert body.index("_tdd_venv_leave") < body.index("_tdd_venv_py create")
    # the prompt says what the venv can stand: (<type>/<python>/<name>/reloc)
    mark = text.split("_tdd_venv_mark_text() {", 1)[1].split("\n}\n", 1)[0]
    assert "printf '/reloc'" in mark


def test_venv_create_has_force_and_deactivate_handles_every_kind():
    text = (shell.scripts_dir() / "venv.sh").read_text()
    assert "--force | -f)" in text and '"create|--force|false"' in text
    assert '"deactivate|--force|false"' in text
    body = text.split("_tdd_venv_deactivate() {", 1)[1].split("\n}\n", 1)[0]
    assert "tdd venv deactivate --force drops it" in body  # stale record
    assert "tdd venv deactivate --force leaves it anyway" in body  # foreign venv
    for means in (
        "conda deactivate",
        "pyenv deactivate",
        "deactivate 2>/dev/null",
        "unset VIRTUAL_ENV",
    ):
        assert means in text, f"deactivate lacks {means}"


def test_the_shell_half_is_only_what_must_change_the_shell():
    """A shell command exists for what an executable cannot do: enter or leave
    a venv, export a variable, put a bin/ on PATH. `pycache` was one and
    changed nothing in the shell -- it only sat beside `venv` in the same
    toolbox -- and has been a Python tool since 2026-09-18. These three are the
    whole shell half; a fourth belongs here only with the same question
    answered, which is why this list is written down rather than globbed."""
    assert sorted(p.name for p in shell.scripts_dir().glob("*.sh")) == sorted(
        [COMMON, "env.sh", "_tdd-env.sh", "venv.sh"]
    )
    assert not (shell.scripts_dir() / "pycache.sh").exists()


def test_env_routes_set_unset_show_and_owns_every_managed_variable():
    text = (shell.scripts_dir() / "env.sh").read_text()
    assert "set | unset | show)" in text
    for opt in (
        "--crypto)",
        "--secrets)",
        "--pypi-uv-publish)",
        "--anthropic | --anthropic=*)",
        "--openai | --openai=*)",
        "--td)",
        # the tdd dir itself survives any prefix
        "TDD_DIR kept (tdd needs it; never unset)",
        "--vars | --vars=*)",
        "--py-idx | --py-idx=*)",
        "--py-default-idx | --py-default-idx=*)",
        "--reveal)",
    ):
        assert opt in text, f"env.sh lacks {opt}"
    # show names _TDD_SYSTEMS only while it is set
    assert '${_TDD_SYSTEMS+"$_TDD_VARS_SYSTEMS"}' in text
    # unset --secrets works off _TDD_SYSTEMS, never off 1Password
    assert "for _tdd_p in $(printf '%s' \"$_TDD_SYSTEMS\")" in text
    assert not (shell.scripts_dir() / "vars.sh").exists(), "vars was folded into env"
    # the extra index only counts with the matching uv strategy; show has 3 groups
    assert "UV_INDEX_STRATEGY" in text and "unsafe-best-match" in text
    for group in (
        "_tdd_vars_show_group TD td",
        "_tdd_vars_show_group PyPi pypi",
        "_tdd_vars_show_group Secrets secrets",
    ):
        assert group in text


def test_the_loader_checks_that_a_pyenv_shim_is_wired():
    text = shell.source_template()
    assert 'pyenv which "$_tdd_b"' in text and "*/shims/*)" in text
    # help is never blocked by a missing requirement
    assert "--help | -h) unset _tdd_a; return 0" in text
    assert '_tdd_fn_check_reqs "$_tdd_cmd" "$@"' in text


def test_prompt_marks_tdd_in_red_and_the_venv_in_green():
    assert "_tdd_ps1_wrap()" in (shell.scripts_dir() / COMMON).read_text()
    template = shell.source_template()
    assert "_tdd_star=\"$(_tdd_ps1_wrap red '*') \"" in template
    # TD_TDD_PROMPT replaces the default verbatim (no space added); empty = none
    assert '_tdd_star="$(_tdd_ps1_wrap red "$TD_TDD_PROMPT")"' in template
    assert "_tdd_star=''" in template
    assert 'PS1="$_tdd_star${PS1-}"' in template
    # re-sourced (a reinstall): the previous marker is removed, never stacked
    assert 'PS1="${PS1/"$_TDD_PROMPT_MARK"/}"' in template
    assert '_TDD_PROMPT_MARK="$_tdd_star"' in template
    venv = (shell.scripts_dir() / "venv.sh").read_text()
    # (<type>/<python>/<name>[/reloc]) in green, written AFTER the star so it
    # stays first
    assert (
        '_tdd_ps1_wrap green "$(_tdd_venv_mark_text "$_tdd_type" "$_tdd_py" '
        '"$_tdd_name" "$_tdd_reloc")"' in venv
    )
    assert "printf '(%s/%s/%s%s)'" in venv
    # the marker tdd-source.sh wrote, not a fresh default star
    assert '_tdd_star="${_TDD_PROMPT_MARK:-}"' in venv
    assert '"$_tdd_star"*) PS1="$_tdd_star$_tdd_mark${_tdd_ps1#"$_tdd_star"}"' in venv


def test_sourcing_says_version_and_dir_in_interactive_shells_only():
    hello = shell.source_template().split(
        "# ---------------------------------------------------------------- hello", 1
    )[1]
    assert "case $- in" in hello and "*i*)" in hello  # interactive shells only
    assert '"$TDD_DIR/VERSION"' in hello
    assert "printf '\\ntdd %s installed at %s -- tdd -h for help\\n\\n'" in hello


def test_tdd_routes_the_short_version_flag_to_tdd_exe():
    text = shell.source_template()
    assert "-V | --version | --reqs)" in text


def test_env_set_takes_provider_refs_a_literal_default_and_a_crypto_value():
    text = (shell.scripts_dir() / "env.sh").read_text()
    # the vault of each selection is a literal, never read from the environment
    assert '_TDD_VAULT_CRYPTO="1p:Employee"' in text
    assert '_TDD_VAULT_SECRETS="1p:dev_xp"' in text
    assert "ONE_PASSWORD" not in text.replace(
        "# provider refs. Literals, not $ONE_PASSWORD_*: a vault is a choice made on the",
        "",
    )
    # --vault is one form for both: a provider ref
    assert "1p:?* | @dev | @admin) ;;" in text and "1p:NAME" in text
    # both selections are one `_1p fetch`, each passing its ref as it is
    assert '_tdd_args=" --crypto=${_tdd_vault:-$_TDD_VAULT_CRYPTO}"' in text
    assert '_tdd_args="$_tdd_args --secrets=${_tdd_vault:-$_TDD_VAULT_SECRETS}"' in text
    assert (
        '_tdd_args="$_tdd_args --pypi-uv-publish=${_tdd_vault:-$_TDD_VAULT_CRYPTO}"'
        in text
    )
    assert "_tdd_vars_apply _1p fetch $(printf '%s' \"$_tdd_args\")" in text
    assert 'tdd-exe "$@"' in text
    assert "tdd-exe system" not in text
    ps1 = (shell.scripts_dir("powershell") / "env.ps1").read_text()
    assert (
        '$fetchArgs += "--crypto=$v"' in ps1 and '$fetchArgs += "--secrets=$v"' in ps1
    )
    assert '$fetchArgs += "--pypi-uv-publish=$v"' in ps1
    assert "_tdd_vars_apply (@('_1p', 'fetch') + $fetchArgs)" in ps1
    assert "tdd-exe @ExeArgs" in ps1 and "tdd-exe system" not in ps1
    # --value: the key itself, at least MIN_SECRET_LEN characters, crypto only
    assert "_TDD_CRYPTO_MIN=12" in text
    assert '[ "${#_tdd_value}" -lt "$_TDD_CRYPTO_MIN" ]' in text
    assert "--value is the crypto key itself; pass --crypto to say so" in text
    # masking by name, in every group: the TD group carries TD_BACKENDS_CRYPTO_KEY
    assert (
        '"$_TDD_VARS_CRYPTO" | *PASSWORD* | *SECRET* | *TOKEN* | *KEY* | *PASS*' in text
    )
    assert '"set|--value|"' in text


def test_a_secret_option_value_is_masked_in_the_log_and_the_resolved_line():
    common = (shell.scripts_dir() / COMMON).read_text()
    assert "_tdd_mask_argv() {" in common
    assert "--(value|password|secret|token|key)" in common
    assert 'echo "command: tdd $(_tdd_mask_argv' in common
    assert '_tdd_info "resolved: tdd $(_tdd_mask_argv "$*")"' in shell.source_template()


def test_the_aliases_section_keeps_gsx_commented_out_with_its_tool():
    """The gsx tool is disabled (`[tool.tdd] disabled = true`); the alias that
    would reach `tdd gsx` is commented out beside it, not removed, so the
    shape stays on record: a function, not `alias` (not expanded
    non-interactively), handing every argument to the command."""
    text = shell.source_template()
    aliases = text.split("---- aliases", 1)[1]
    assert '# gsx() {\n#     tdd gsx "$@"\n# }' in aliases
    assert "\ngsx() {" not in text  # nothing live: `tdd gsx` is not a command
    assert "alias gsx=" not in text


def test_every_shell_command_with_defaults_has_the_config_action():
    # the same action every Python tool gets from common.core.config
    common = (shell.scripts_dir() / COMMON).read_text()
    assert "_tdd_config_action() {" in common
    for piece in ("--show", "--default", "--create", "--force"):
        assert piece in common.split("_tdd_config_action() {", 1)[1]
    # write and replace, never half a config
    assert 'mv "$_tdd_cfg_tmp" "$_tdd_cfg_file"' in common
    # and the template is the command's own declarations, not a second list
    assert 'command -v "tdd_defaults_$1"' in common
    # --force rewrites the template but keeps what the file set and what it keeps
    assert '_tdd_config_template "$_tdd_cfg_cmd" $_tdd_cfg_keepcur' in common
    assert "keep = ($0 !~ /^\\[options[].]/)" in common
    for name in ("venv", "env", "_tdd-env"):
        text = (shell.scripts_dir() / f"{name}.sh").read_text()
        assert f"_tdd_config_action {name}" in text, name
        assert f"tdd_defaults_{name}()" in text, name


def test_the_config_template_is_tables_only_and_cannot_fail_on_its_last_test():
    """The template lists no option at its built-in default -- that would put
    today's defaults in the reader's copy -- and it says so once, in two lines.

    The `return 0` is not decoration: the function ends on a conditional that is
    false whenever the file keeps no tables of its own, and the caller reads that
    status as "cannot write". Without it, `config --create --force` fails on any
    config that is nothing but options, which is most of them."""
    common = (shell.scripts_dir() / COMMON).read_text()
    body = common.split("_tdd_config_template() {", 1)[1].split("\n}\n", 1)[0]
    assert "[options.<SUBCOMMAND>]" in body and "double quotes" in body
    # no `# key = default` line, and no per-option help comment above one
    assert "printf '# %s = %s" not in common
    assert "only for `tdd" not in common
    assert body.rstrip().endswith("return 0")


def _config_show(
    resource_folder,
    shell_bin: str,
    tty: bool,
    no_color: bool = False,
) -> str:
    """Run config_show.sh -- the shared `config --show` for a made-up command,
    a stub `tdd-exe` saying its file sets `type = "uv"` -- and return what it
    wrote. TDD_DIR names a directory that does not exist: `--show` reads and
    writes nothing but the file it reports on.
    """
    import os
    import pty
    import select
    import subprocess

    argv = [
        shell_bin,
        resource_folder / "config_show.sh",
        shell.scripts_dir() / COMMON,
    ]
    env = {**os.environ, "TDD_DIR": "/no/such/dir"}
    env.pop("NO_COLOR", None)
    if no_color:
        env["NO_COLOR"] = "1"
    if not tty:
        done = subprocess.run(
            argv, check=False, capture_output=True, text=True, env=env
        )
        assert done.returncode == 0, done.stderr
        return done.stdout
    # a real terminal, because every paint is a terminal's alone
    master, slave = pty.openpty()
    child = subprocess.Popen(
        argv,
        stdout=slave,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        env=env,
    )
    os.close(slave)
    out = b""
    while select.select([master], [], [], 30)[0]:
        try:
            chunk = os.read(master, 65536)
        except OSError:  # the child closed its end
            break
        if not chunk:
            break
        out += chunk
    assert child.wait() == 0, child.stderr.read().decode()
    os.close(master)
    return out.decode().replace("\r\n", "\n")


def test_config_show_paints_a_built_in_green_and_what_the_file_sets_blue(
    resource_folder,
):
    """The twin of common.core.config.show, to the escape: a value at its
    built-in default in green, a value the file sets in blue with that built-in
    named in white beside it, and every line -- headers included -- carrying
    its own paint, so the message reads the same either way.

    Two traps this pins. A paint decided inside `$(...)` is never emitted (fd 1
    there is the capture pipe, so `[ -t 1 ]` says "no terminal"), which is how
    the highlight was invisible for as long as it existed; and `$var[options]`
    is an array subscript in zsh, which is fatal rather than merely wrong.
    """
    import shutil

    green, blue, white, off = "\033[32m", "\033[38;5;33m", "\033[37m", "\033[0m"
    painted = _config_show(resource_folder, "bash", tty=True)
    # the message paints itself, so the renderer must not wrap it a second time
    assert painted.startswith(f"{green}/no/such/dir/demo.toml  (no file yet){off}\n")
    assert f"{green}[options]{off}" in painted
    assert f"{green}[options.create]{off}" in painted
    assert f'  {green}python = "3.12"{off}\n' in painted
    assert (
        f'  {blue}type = "uv"{off}   {white}(built in default: "pyenv"){off}\n'
    ) in painted

    # a pipe and NO_COLOR get the same lines with no escape at all
    plain = _config_show(resource_folder, "bash", tty=False)
    assert "\033" not in plain
    assert 'type = "uv"   (built in default: "pyenv")\n' in plain
    assert 'python = "3.12"\n' in plain
    assert _config_show(resource_folder, "bash", tty=True, no_color=True) == plain

    if shutil.which("zsh"):  # the other shell tdd is sourced into
        assert _config_show(resource_folder, "zsh", tty=True) == painted


def test_tdd_help_is_laid_out_by_the_same_engine_as_every_command_help():
    """`tdd -h` named the commands and never what `tdd` itself takes -- not even
    --help -- and painted itself by hand, so the front door looked like a
    different program from the commands behind it.

    It goes through `_tdd_help_text` now, which is what a command's help uses:
    that is where the heading goes bold, the term goes cyan, a long summary
    wraps, `options:` lands after the commands, and the three options every
    command shares are supplied. So the two cannot drift -- and what is left
    here is only what is tdd's own.
    """
    text = shell.source_template()
    body = text.split("_tdd_help() {", 1)[1].split("\n}\n", 1)[0]
    assert "_tdd_help_text <<HELP" in body
    # printed, never captured: inside $(...) the tty test sees the capture pipe
    assert '"$(_tdd_help_text' not in body
    # plain text in, so the sections are bare `word:` lines the engine knows --
    # and the same ones argparse prints, `positional arguments:` included
    for heading in ("positional arguments:", "options:"):
        assert f"\n{heading}\n" in body, heading
    # and nothing about a command's config file: `config` is a command's own
    # action, not something the front door takes or explains
    assert "config" not in body
    # the commands are a nested block under SUBCOMMAND, indented four, the way
    # argparse lays a subparser list out
    assert "  SUBCOMMAND\n" in body and 'printf "%s%s  %s' in body
    # the * marking a shell command sits in the margin, never in the name: both
    # prefixes are four wide, so every command name starts in one column
    assert '"  * " : "    "' in body
    # its own three; the shared three come from the engine, not from here
    for option in ("--dir TDD_PATH", "--version, -V", "--reqs [TOOL]"):
        assert option in body, option
    assert "--help, -h" not in body and "--verbose, -v" not in body
    # nothing paints itself any more
    assert "_tdd_hb" not in body and "\\033[36m" not in body
    # json says the same six
    assert '\\"options\\":' in body


def test_every_shell_command_helps_the_way_argparse_does(tmp_path):
    """One shape for every help in the repo, `tdd gsx`'s: a usage line naming
    the command as it is run, a description, the subcommands as a nested block
    under SUBCOMMAND, then options.

    And a subcommand answers -h for itself. The shell half used to print the
    whole command's help whatever you asked about, which is why its listing
    carried paragraphs -- there was nowhere else for them. Now the listing is
    one line per subcommand and the paragraph is that subcommand's description.
    """
    # the help function's stem is the command's own, and predates the names
    helps = {
        "venv": "_tdd_venv_help",
        "env": "_tdd_vars_help",
        "_tdd-env": "_tdd_env_help",
    }
    for name, stem in helps.items():
        text = (shell.scripts_dir() / f"{name}.sh").read_text()
        top = text.split(f"{stem}() {{", 1)
        assert len(top) == 2, name
        top = top[1].split("HELP\n}", 1)[0]
        assert (
            f"usage: tdd {name} [-h] [-v] [--format {{json,view}}] SUBCOMMAND ..."
            in top
        ), name
        assert "\npositional arguments:\n  SUBCOMMAND\n" in top, name
        # every subcommand in the listing is one line: no continuation under it
        listing = top.split("positional arguments:\n  SUBCOMMAND\n", 1)[1]
        listing = listing.split("\n\n", 1)[0]
        assert listing.strip(), name
        for line in listing.splitlines():
            assert line.startswith("    ") and line[4] != " ", f"{name}: {line!r}"
        # and each of those has a help function of its own
        for line in listing.splitlines():
            sub = line.strip().split("  ", 1)[0]
            if sub == "config":  # the shared layer answers for that one
                continue
            assert f"_help_{sub.replace('-', '_')}()" in text, f"{name} {sub}"


def test_env_show_groups_and_masks_a_certificate():
    """`show` prints three groups and can print one, and a name that says the
    value is a credential is masked -- now including a PEM, which is both a
    credential and unreadable in a listing."""
    text = (shell.scripts_dir() / "env.sh").read_text()
    assert "*_PEM* | *PEM_*" in text  # either spelling, anywhere in the name
    # --group takes the three groups show prints, and all of them
    assert "all | td | pypi | secrets)" in text
    assert '"show|--group|all"' in text  # configurable like every other option
    for group in ("td", "pypi", "secrets"):
        assert f"_tdd_vars_wanted {group}" in text, group


def test_env_can_resource_the_generated_source_file():
    """Every shell file is linked to the checkout except tdd-source.sh, which
    tdd-install generates -- so a reinstall does not reach a shell that already
    sourced it. `tdd env tdd-source` is how that shell catches up, and it
    belongs to `env` because it changes this shell.

    The greeting the file prints when a shell first loads it is suppressed on
    the way through: two announcements of one thing, and in --format json a line
    that is not JSON."""
    text = (shell.scripts_dir() / "env.sh").read_text()
    assert "_tdd_vars_tdd_source()" in text and "tdd-source)" in text
    assert "_TDD_RESOURCING=1" in text and "unset _TDD_RESOURCING" in text
    source = shell.source_template()
    assert '[ -n "${_TDD_RESOURCING:-}" ] && return 0' in source


def test_tdd_help_full_collects_every_command_and_skips_the_launchers():
    """`tdd --help full` is this help and then every command's, for a reader
    hunting a command whose name they cannot remember.

    A launcher is skipped and says so: `tdd tdk -h` is not tdd's help to print.
    A launcher owns no options, so every argument -- -h included -- goes to the
    real program, which would need a managed venv and would answer for itself.
    """
    text = shell.source_template()
    body = text.split("_tdd_help_full() {", 1)[1].split("\n}\n", 1)[0]
    assert "_tdd_help\n" in body  # this help first
    assert 'tdd "$_tdd_n" --help' in body  # then each command's
    # which are launchers comes from the catalog, never from a list kept here
    assert "select(.value.launcher)" in body
    assert "_tdd_skipped" in body and "hands every argument" in body
    # and the word is only reachable as `--help full`
    assert "full) _tdd_help_full ;;" in text
    assert "unknown help topic" in text


def test_a_foreign_venv_refusal_names_a_command_that_works():
    """`create` and `activate` refuse under a venv tdd did not activate, and
    used to say "run tdd venv deactivate first" -- which refuses in turn, since
    that one will not leave a venv it did not enter without --force. The advice
    cost a round trip to find that out, so it names what works."""
    text = (shell.scripts_dir() / "venv.sh").read_text()
    # the refusals themselves, not the help text that describes them
    foreign = [
        line
        for line in text.splitlines()
        if "_tdd_error" in line and "a venv tdd did not activate is" in line
    ]
    assert len(foreign) == 2, foreign  # a foreign venv alone, and one over a managed
    for line in foreign:
        assert "tdd venv deactivate --force" in line, line
    # and the deactivate being pointed at says the same thing when it refuses
    assert "--force leaves it anyway" in text
    # plain `deactivate` stays the advice where it works: an ACTIVE MANAGED venv
    # is exactly what it will leave, and that is what delete complains about
    for line in text.splitlines():
        if "run tdd venv deactivate first" in line:
            assert "is active;" in line and "did not activate" not in line, line


def test_deactivate_force_is_idempotent():
    """`--force` asks to be out of any venv. Out is where you are when none is
    active, so that is an ok, not "no venv is active" and exit 1 -- otherwise
    every script that wants a clean shell has to swallow a failure that means
    "already fine", and swallowing it hides the ones that mean something."""
    lines = (shell.scripts_dir() / "venv.sh").read_text().splitlines()
    start = next(
        i
        for i, line in enumerate(lines)
        if line.strip() == 'if [ -z "$_tdd_current" ]; then'
    )
    branch = "\n".join(lines[start : start + 12])
    assert '"$_tdd_force" = 1' in branch and "no venv was active" in branch
    # and without --force it is still an error worth reporting
    assert '_tdd_error "no venv is active"' in branch


def test_the_defaults_command_is_gone_in_favour_of_config():
    assert not (shell.scripts_dir() / "defaults.sh").exists()
    # the old shared file is gone, and so is every mention of it: a command's
    # defaults live in its own <command>.toml, reached through its own `config`
    text = shell.source_template()
    assert "default-opts" not in text and "defaults.sh" not in text
    for name in ("venv", "env", "_tdd-env"):
        assert "_tdd_config_action" in (shell.scripts_dir() / f"{name}.sh").read_text()


def test_the_shell_paints_help_the_way_the_python_half_does():
    common = (shell.scripts_dir() / COMMON).read_text()
    layout = (shell.scripts_dir() / "help.awk").read_text()
    # the same two colours, and only for a terminal
    assert 'if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then' in common
    assert '-f "${_TDD_COMMON_SH%/*}/help.awk"' in common
    assert "function paintline(" in layout and "function paint(" in layout
    assert "bold l off" in layout and "termcol substr(l" in layout
    # every finished line goes out through it
    assert "print paint(" in layout
    # and `tdd -h` is one of its callers rather than a second painter: it prints
    # the engine's output straight out, the way a command's help does
    assert "_tdd_help_text <<HELP" in shell.source_template()


# ------------------------------------------------------------ the powershell half
# The same commands, written twice. A family is the shell the user is in, not
# the operating system they are on: PowerShell 7 runs on macOS, Linux and
# Windows, so these files are as much a mac developer's as a Windows one's.

PS_COMMON = "common.ps1"


def _ps_dir():
    return shell.scripts_dir(shell.POWERSHELL)


def _ps_command_files():
    return [p for p in _ps_dir().glob("*.ps1") if p.name != PS_COMMON]


def _registered_summaries(paths) -> dict[str, str]:
    import re

    found = {}
    for path in paths:
        for line in path.read_text().splitlines():
            match = re.match(r'^tdd_fn_register\s+(\S+)\s+"([^"]*)"', line)
            if match:
                found[match.group(1)] = match.group(2)
    return found


def test_both_families_register_the_same_commands_with_the_same_summaries():
    """One command, written twice. The generator refuses to build when these
    drift, because `tdd help` has to read the same whichever shell you are in;
    this says so at the level a reader can fix."""
    unix = _registered_summaries(_command_files())
    powershell = _registered_summaries(_ps_command_files())
    assert powershell == unix, {
        "only in unix": sorted(set(unix) - set(powershell)),
        "only in powershell": sorted(set(powershell) - set(unix)),
    }


def test_every_powershell_command_loads_the_shared_layer_and_defines_its_pair():
    for path in _ps_command_files():
        text = path.read_text()
        name = next(iter(_registered_summaries([path])))
        assert "$env:_TDD_COMMON_PS1" in text, f"{path.name} does not load common.ps1"
        assert f"function tddfn_{name}" in text, f"{path.name} defines no tddfn_{name}"
        assert f"function tdd_defaults_{name}" in text, f"{path.name} has no defaults"
        assert "_tdd_help_text" in text, f"{path.name} has no help text"


def test_powershell_commands_speak_events_and_never_the_host():
    """The guidelines' rule in this family's terms: a command emits events and
    nothing else. Write-Host cannot be captured or redirected, and a bare
    Write-Output at statement level is a message that bypassed the renderer --
    and, worse here, becomes part of the function's return value."""
    for path in _ps_command_files() + [_ps_dir() / PS_COMMON]:
        text = path.read_text()
        assert "Write-Host" not in text, f"{path.name} writes to the host"
        for helper in ("_tdd_ok", "_tdd_error"):
            assert helper in text, f"{path.name} does not call {helper}"


def test_powershell_status_never_travels_as_a_return_value():
    """In PowerShell a function's success-stream output IS its return value, so
    `return 1` next to an ok message puts a stray 1 in the caller's output and
    an assigning caller swallows the message. Status goes in $_TDD_RC."""
    import re

    for path in _ps_command_files():
        text = path.read_text()
        stray = [
            line.strip()
            for line in text.splitlines()
            if re.search(r"\breturn\s+[01]\b", line)
        ]
        assert not stray, f"{path.name} returns a status: {stray}"
        assert "_TDD_RC" in text or "_tdd_failed" in text, (
            f"{path.name} never consults the status"
        )


def test_the_powershell_family_needs_no_external_binary_of_its_own():
    """The one difference between the families' requirements: the POSIX half
    builds its JSON with jq and lays out its help with awk, and declares both
    beside common.sh. PowerShell has ConvertTo-Json and the layout is written
    out, so there is no common.bin-reqs.txt here -- and a command's own
    declarations are then exactly what it needs."""
    assert not (_ps_dir() / "common.bin-reqs.txt").exists()
    text = (_ps_dir() / PS_COMMON).read_text()
    assert "ConvertTo-Json" in text and "_tdd_help_text" in text


def test_every_powershell_bin_reqs_file_sits_beside_its_script():
    for reqs in _ps_dir().glob("*.bin-reqs.txt"):
        stem = reqs.name[: -len(".bin-reqs.txt")]
        assert (reqs.parent / f"{stem}.ps1").is_file(), f"{reqs.name} has no {stem}.ps1"


def test_a_command_declares_the_same_binaries_in_both_families():
    """What a command shells out to is the command's, not the shell's: `venv`
    drives pyenv, uv and conda whichever half is running it."""
    for path in _ps_command_files():
        stem = path.stem
        ps_file = _ps_dir() / f"{stem}.bin-reqs.txt"
        unix_file = shell.scripts_dir() / f"{stem}.bin-reqs.txt"
        ps_reqs = _bin_reqs(ps_file) if ps_file.exists() else []
        unix_reqs = _bin_reqs(unix_file) if unix_file.exists() else []
        assert ps_reqs == unix_reqs, stem


def test_both_loader_templates_ship_and_carry_the_placeholder():
    for family in shell.FAMILIES:
        assert "__TDD_DIR__" in shell.source_template(family), family
    assert sorted(shell.INSTALLED.values()) == ["tdd-source.ps1", "tdd-source.sh"]


def test_the_powershell_loader_loads_at_its_own_top_level():
    """PowerShell dot-sources into the *current* scope, so a `. $file` inside a
    function defines that file's functions in the function and loses them on
    return -- which left every helper unreachable until it was caught by
    running it. The load is this file's own top-level business."""
    text = shell.source_template(shell.POWERSHELL)
    body = text.split("function tdd {", 1)[0]
    for inside in ("_tdd_locate_common", "_tdd_load_commands"):
        assert f"function {inside}" not in text, f"{inside} would load into itself"
    assert ". $env:_TDD_COMMON_PS1" in body
    assert ". $_tdd_file.FullName" in text


def test_the_powershell_files_parse(resource_folder):
    """A syntax error in a dot-sourced file breaks the session that loads it,
    and nothing else here would catch one. Skipped where pwsh is not installed;
    the family still ships, it is just not parsed on this machine."""
    import shutil
    import subprocess

    import pytest

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh not installed")
    files = [
        _ps_dir() / PS_COMMON,
        *_ps_command_files(),
        shell._root() / shell.TEMPLATES[shell.POWERSHELL],
    ]
    # -File, not -Command: after `-Command`, `--` is PowerShell's unary
    # operator, not an end-of-flags marker, so an argument list there never
    # arrived -- this test once passed on an empty file list.
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", resource_folder / "parse.ps1", *files],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout or done.stderr
    assert len(files) == 5 and all(f.is_file() for f in files)


def _half(resource_folder, shell_bin: str, script: str, *args) -> list:
    """The argv that runs `<script>.sh` or `<script>.ps1` from the resources in
    one half, after the paths of that half's shared layer and env command."""
    if shell_bin == "pwsh":
        return [
            shell_bin,
            "-NoProfile",
            "-File",
            resource_folder / f"{script}.ps1",
            _ps_dir() / PS_COMMON,
            _ps_dir() / "env.ps1",
            *args,
        ]
    return [
        shell_bin,
        resource_folder / f"{script}.sh",
        shell.scripts_dir() / COMMON,
        shell.scripts_dir() / "env.sh",
        *args,
    ]


def _masked(resource_folder, shell_bin: str, name: str, value: str) -> str:
    """The `show` row one half produces for a set, secret-named variable."""
    import os
    import subprocess

    argv = _half(resource_folder, shell_bin, "show_row", name)
    # Each half refuses to load without the path to its own shared layer: that
    # is how a command file says what it depends on.
    done = subprocess.run(
        argv,
        check=False,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            name: value,
            "NO_COLOR": "1",
            "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
            "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
        },
    )
    assert done.returncode == 0, done.stderr or done.stdout
    return done.stdout.strip()


def test_a_multi_line_secret_is_masked_once_not_once_per_line(resource_folder):
    """`show` masked with `cut -c1-2`, which is line-oriented: a certificate
    came back as the first two characters of EVERY line, so four readable lines
    of it printed in a listing whose only job is to mask -- and the same string
    went into the json `value`. Two characters of the whole value now, whatever
    it contains, and the same in both halves.

    The test beside this one greps the source for the name patterns, which is
    exactly why this survived: nothing ran the masking."""
    import shutil

    import pytest

    pem = (resource_folder / "certificate.pem").read_text()
    cases = {
        "TD_MASKTEST_PEM": (pem, "--****"),
        "TD_MASKTEST_PASSWORD": ("hunter2", "hu****"),
        "TD_MASKTEST_KEY": ("x", "x****"),  # shorter than the prefix: shown whole
        "TD_MASKTEST_TOKEN": ("", "****"),
    }
    halves = ["bash", "zsh"]
    if shutil.which("pwsh"):
        halves.append("pwsh")
    for shell_bin in halves:
        if shutil.which(shell_bin) is None:
            continue
        for name, (value, want) in cases.items():
            row = _masked(resource_folder, shell_bin, name, value)
            assert row == f"{name}={want}", (shell_bin, name, row)
            assert "\n" not in row, (shell_bin, name, row)
    if "pwsh" not in halves:
        pytest.skip("pwsh not installed; the POSIX half was still checked")


INDEX_DEV = "https://d3mm0r95u5i3hf.cloudfront.net/simple/"
INDEX_PROD = "https://pypi.tabsdata.com/simple/"


def test_every_definition_of_the_index_markers_agrees():
    """@dev and @prod are one fact about the org, written in three files: each
    family's shared layer, and the smoke scripts' own engine -- those are
    standalone bash that sources nothing of tdd's. Three copies only work if
    something holds them in step."""
    import re

    from tabsdata_dev import shell as shell_pkg

    root = shell_pkg._root().parents[3]  # the checkout, for smoke-tool/
    files = {
        "common.sh": (shell.scripts_dir() / COMMON).read_text(),
        "common.ps1": (_ps_dir() / PS_COMMON).read_text(),
    }
    smoke_engine = root / "smoke-tool" / "_common.sh"
    if smoke_engine.is_file():  # absent in a wheel install of the shell package
        files["_common.sh"] = smoke_engine.read_text()
    assert len(files) >= 2
    for name, text in files.items():
        found = set(re.findall(r'"(https://[^"]+)"', text)) | set(
            re.findall(r"'(https://[^']+)'", text)
        )
        assert INDEX_DEV in found, f"{name} does not define the dev index"
        assert INDEX_PROD in found, f"{name} does not define the prod index"


def _resolved(
    resource_folder,
    shell_bin: str,
    option: str,
    value: str,
) -> tuple[int, str]:
    """What one half exports for `env set <option> <value>`: the exit status and
    the variable it set."""
    import os
    import subprocess

    done = subprocess.run(
        _half(resource_folder, shell_bin, "set_index", option, value),
        check=False,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "NO_COLOR": "1",
            "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
            "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
            "UV_INDEX": "",
            "UV_DEFAULT_INDEX": "",
        },
    )
    rc, uv_index, uv_default_index = done.stdout.splitlines()[:3]
    return int(rc), uv_index if option == "--py-idx" else uv_default_index


def test_the_index_options_take_the_markers_in_both_halves(resource_folder):
    """`--py-idx @dev` used to export the literal `@dev`, which uv then read as
    a URL. Both index options resolve, in both halves, and an unknown marker is
    refused rather than exported."""
    import shutil

    halves = [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]
    for shell_bin in halves:
        for option in ("--py-idx", "--py-default-idx"):
            assert _resolved(resource_folder, shell_bin, option, "@dev") == (
                0,
                INDEX_DEV,
            ), (
                shell_bin,
                option,
            )
            assert _resolved(resource_folder, shell_bin, option, "@prod") == (
                0,
                INDEX_PROD,
            ), (
                shell_bin,
                option,
            )
            plain = "https://mine.example/simple/"
            assert _resolved(resource_folder, shell_bin, option, plain) == (0, plain), (
                shell_bin,
                option,
            )
            rc, value = _resolved(resource_folder, shell_bin, option, "@staging")
            assert rc == 1 and value == "", (shell_bin, option, rc, value)
            # @dev:NAME is namespace NAME on the dev index (tdd pypi push --at)
            for given, want in (
                ("@dev:tucu", "https://d3mm0r95u5i3hf.cloudfront.net/tucu/"),
                # @local[::PORT][:NAME] is tdd pypi serve on this machine
                ("@local", "http://localhost:8000/simple/"),
                ("@local:tucu", "http://localhost:8000/tucu/"),
                ("@local::9000", "http://localhost:9000/simple/"),
                ("@local::9000:tucu", "http://localhost:9000/tucu/"),
            ):
                assert _resolved(resource_folder, shell_bin, option, given) == (
                    0,
                    want,
                ), (shell_bin, option, given)
            for bad in (
                "@dev:",
                "@local:",
                "@local::",
                "@local::9000:",
                "@dev:files",
                "@dev:Tucu",
                "@prod:tucu",
                "@localx",
                "@local::0",
                "@local::65536",
                "@local::x",
                "@local:a:b",
            ):
                rc, value = _resolved(resource_folder, shell_bin, option, bad)
                assert rc == 1 and value == "", (shell_bin, option, bad, rc, value)


def test_powershell_says_why_a_bare_marker_arrives_empty():
    """`--py-idx @dev` typed bare in PowerShell is splatting syntax: it expands
    an undefined variable and arrives as no argument at all. Without this the
    command answers "nothing selected", which names the wrong problem."""
    text = (_ps_dir() / "env.ps1").read_text()
    assert "PowerShell splatting and arrives empty" in text
    assert "quote it" in text
    # and the POSIX half refuses an empty value too, just without the reason
    assert (
        '[ -n "$_TDD_INDEX_RESOLVED" ]' in (shell.scripts_dir() / "env.sh").read_text()
    )


def test_the_powershell_loader_passes_an_unquoted_comma_list_as_typed(
    resource_folder,
):
    """`tdd mexe --dirs a,b` under pwsh reached the command as `--dirs "a b"`:
    PowerShell parses an unquoted `a,b` as an array and [string] joins an
    array with spaces. The loader joins it back with the commas that were
    typed, for every comma-separated option of every command."""
    import shutil
    import subprocess

    import pytest

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh not installed")
    source = shell.source_template(shell.POWERSHELL)
    assert source.count("@(_tdd_argv_text $args)") == 2  # tdd and tdd-fn
    loader = shell._root() / shell.TEMPLATES[shell.POWERSHELL]
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", resource_folder / "argv_text.ps1", loader],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "0|",
        "1|x",
        "5|--dirs|a,b|git|two words|1,2,3",
    ]


def test_the_powershell_entry_points_set_lastexitcode_from_tdd_rc(resource_folder):
    """common.ps1 promises the dispatcher copies $_TDD_RC to $LASTEXITCODE; only
    tdd-exe's native call ever set it, so a shell command's failure read as 0.
    Each public entry point now wraps its body and copies the status once, on
    the way out, passing its arguments through untouched -- an unquoted a,b
    stays ONE array argument, which the body's _tdd_argv_text joins back."""
    import shutil
    import subprocess

    import pytest

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh not installed")
    loader = shell._root() / shell.TEMPLATES[shell.POWERSHELL]
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", resource_folder / "lastexitcode.ps1", loader],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    expected = ["2|3|x", "rc=3", "3|0|--dirs|[a,b]", "rc=0"]
    assert done.stdout.splitlines() == expected * 3


def test_the_powershell_loader_warns_once_below_powershell_7(resource_folder):
    """tdd is written for PowerShell 7; Windows PowerShell 5.1 is not refused,
    but told, once, that nothing is promised for it -- and 7 is told nothing."""
    import shutil
    import subprocess

    import pytest

    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("pwsh not installed")
    loader = shell._root() / shell.TEMPLATES[shell.POWERSHELL]
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", resource_folder / "old_powershell.ps1", loader],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines() == [
        "== 7.4.6",
        "== 5.1.19041",
        (
            "tdd: written for PowerShell 7 (pwsh); this is PowerShell 5.1.19041, "
            "where it is not tested and may not work"
        ),
    ]


def test_a_shell_command_named_with_an_underscore_is_hidden_like_a_tool():
    """`_tdd-env` is plumbing, as `_venv` and `_1p` are: both loaders leave a
    `_` shell command out of `tdd help`, and `-x` lists it, as `tdd-exe
    --porcelain -x` does for tools."""
    sh = shell.source_template()
    assert 'case "$_n" in _*) [ -n "${_TDD_ALL:-}" ] || continue ;; esac' in sh
    ps1 = shell.source_template(shell.POWERSHELL)
    assert (
        "if ($entry.Name.StartsWith('_') -and -not $global:_TDD_ALL) { continue }"
        in ps1
    )
    for family, suffix in ((shell.UNIX, ".sh"), (shell.POWERSHELL, ".ps1")):
        text = (shell.scripts_dir(family) / f"_tdd-env{suffix}").read_text()
        assert "tdd_fn_register _tdd-env " in text


def _pypi_uv_publish(resource_folder, shell_bin: str, tmp_path) -> tuple[str, str]:
    """`env set --pypi-uv-publish` then `env unset --pypi-uv-publish` in one half, against
    a stand-in `tdd-exe` that records its argv and prints what `_1p fetch`
    would: (the argv it got, `rc USER PASS` after set + `rc USER PASS` after
    unset)."""
    import os
    import shutil
    import subprocess

    calls = tmp_path / "argv"
    fake = tmp_path / "tdd-exe"
    shutil.copy(resource_folder / "fake_tdd_exe.sh", fake)
    fake.chmod(0o755)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("UV_PUBLISH_USERNAME", "UV_PUBLISH_PASSWORD")
    }
    done = subprocess.run(
        _half(resource_folder, shell_bin, "pypi_uv_publish"),
        check=False,
        capture_output=True,
        text=True,
        env={
            **env,
            "FAKE_TDD_EXE_CALLS": str(calls),
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "NO_COLOR": "1",
            "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
            "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
        },
    )
    return calls.read_text().strip(), done.stdout.strip()


def test_pypi_uv_publish_exports_uv_publishs_names_from_the_crypto_vault(
    tmp_path,
    resource_folder,
):
    """`env set --pypi-uv-publish` asks `_1p fetch` for the upload credentials in the
    crypto key's vault and exports what it prints -- UV_PUBLISH_USERNAME and
    UV_PUBLISH_PASSWORD, the names uv publish reads -- and `unset --pypi-uv-publish` removes
    both, in every half."""
    import shutil

    for shell_bin in [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]:
        run = tmp_path / shell_bin
        run.mkdir()
        argv, out = _pypi_uv_publish(resource_folder, shell_bin, run)
        assert argv == "_1p fetch --pypi-uv-publish=1p:Employee", (shell_bin, argv)
        assert out.splitlines() == ["0 __token__ p w", "0 unset unset"], (
            shell_bin,
            out,
        )


def test_unset_all_removes_every_selection_but_vars(resource_folder):
    """`env unset --all` is every selection that takes no value: one variable
    of each goes, a variable no selection names stays, in every half."""
    import os
    import shutil
    import subprocess

    for shell_bin in [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]:
        done = subprocess.run(
            _half(resource_folder, shell_bin, "unset_all"),
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={
                **os.environ,
                "NO_COLOR": "1",
                "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
                "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
            },
        )
        assert done.stdout.split() == ["0", "KEEP_ME"], (shell_bin, done.stdout)


def test_env_sets_and_unsets_a_system_and_a_domain_under_their_names(
    tmp_path,
    resource_folder,
):
    """`env set --sys NAME --domain NAME` applies what `system|domain info
    --format export --prefix NAME` prints, NAME uppercased -- a quoted value
    intact -- and `unset` with the same options removes every `NAME__*`
    variable and nothing else, in every half. A name that cannot start a
    variable is refused before anything runs."""
    import os
    import shutil
    import subprocess

    for shell_bin in [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]:
        run = tmp_path / shell_bin
        run.mkdir()
        calls = run / "argv"
        shutil.copy(resource_folder / "fake_tdd_info.sh", run / "tdd-exe")
        (run / "tdd-exe").chmod(0o755)
        done = subprocess.run(
            _half(resource_folder, shell_bin, "descriptor"),
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={
                **os.environ,
                "FAKE_TDD_EXE_CALLS": str(calls),
                "PATH": f"{run}{os.pathsep}{os.environ['PATH']}",
                "NO_COLOR": "1",
                "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
                "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
            },
        )
        assert calls.read_text().splitlines() == [
            "system info --sys pg --format export --prefix PG",
            "domain info --domain my_dom --format export --prefix MY_DOM",
        ], shell_bin
        assert done.stdout.splitlines() == [
            "0",
            "PG__HOST=127.0.0.1",
            "PG__PASSWORD=p w",
            "MY_DOM__HOST=127.0.0.1",
            "MY_DOM__PASSWORD=p w",
            "0",
            "PG_OTHER",
            "bad 1",
        ], (shell_bin, done.stdout, done.stderr)


def test_env_set_passes_a_vault_alias_on_and_refuses_an_unknown_one(
    tmp_path,
    resource_folder,
):
    """`env set --secrets --vault @admin` hands the alias to `_1p fetch` as it
    is -- `_1p` resolves it -- and an unknown `@name` is refused before
    anything runs, in every half."""
    import os
    import shutil
    import subprocess

    for shell_bin in [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]:
        run = tmp_path / shell_bin
        run.mkdir()
        calls = run / "argv"
        fake = run / "tdd-exe"
        shutil.copy(resource_folder / "fake_tdd_exe.sh", fake)
        fake.chmod(0o755)
        done = subprocess.run(
            _half(resource_folder, shell_bin, "vault_alias"),
            check=False,
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "FAKE_TDD_EXE_CALLS": str(calls),
                "PATH": f"{run}{os.pathsep}{os.environ['PATH']}",
                "NO_COLOR": "1",
                "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
                "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
            },
        )
        assert done.stdout.split() == ["0", "1"], (shell_bin, done.stdout, done.stderr)
        assert calls.read_text().splitlines() == ["_1p fetch --secrets=@admin"], (
            shell_bin
        )


def test_env_sets_an_ai_key_from_its_system_and_fetches_the_crypto_key_it_needs(
    tmp_path,
    resource_folder,
):
    """`env set --anthropic [SYS] --openai [SYS]` exports one variable each,
    `ANTHROPIC__API_KEY` and `OPENAI__API_KEY`, from `system info --key API_KEY`
    of SYS -- the type's own name when none is given, and whatever SYS is
    called -- after fetching `_TDD_CRYPTO_KEY` when the shell has none, and
    only then; `unset` removes both and leaves the crypto key, in every half."""
    import os
    import shutil
    import subprocess

    names = ("_TDD_CRYPTO_KEY", "ANTHROPIC__API_KEY", "OPENAI__API_KEY")
    for shell_bin in [s for s in ("bash", "zsh", "pwsh") if shutil.which(s)]:
        run = tmp_path / shell_bin
        run.mkdir()
        calls = run / "argv"
        shutil.copy(resource_folder / "fake_tdd_ai.sh", run / "tdd-exe")
        (run / "tdd-exe").chmod(0o755)
        done = subprocess.run(
            _half(resource_folder, shell_bin, "ai_keys"),
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={
                **{k: v for k, v in os.environ.items() if k not in names},
                "FAKE_TDD_EXE_CALLS": str(calls),
                "PATH": f"{run}{os.pathsep}{os.environ['PATH']}",
                "NO_COLOR": "1",
                "_TDD_COMMON_SH": str(shell.scripts_dir() / COMMON),
                "_TDD_COMMON_PS1": str(_ps_dir() / PS_COMMON),
            },
        )
        info = "system info --sys {} --format export --prefix {} --key API_KEY"
        assert calls.read_text().splitlines() == [
            "_1p fetch --crypto=1p:Employee",
            info.format("anthropic", "ANTHROPIC"),
            info.format("my_llm", "OPENAI"),
            info.format("claude", "ANTHROPIC"),
        ], (shell_bin, done.stdout, done.stderr)
        assert done.stdout.splitlines() == [
            "0|fetched-crypto-key|sk anthropic|sk my_llm",
            "0|fetched-crypto-key|sk claude|sk my_llm",
            "0|fetched-crypto-key|unset|unset",
            "bad 1",
        ], (shell_bin, done.stdout, done.stderr)


def _scratch_tdd_dir(tmp_path, resource_folder):
    """A tdd dir with the real loader and just enough behind it: the shells env
    (this interpreter, which has the shell package) and a stub tdd-exe."""
    import shutil

    tdd_dir = tmp_path / "tdd"
    for env in ("shells", "tdd"):
        python = tdd_dir / "tdd-venvs" / env / "bin" / "python"
        python.parent.mkdir(parents=True)
        shutil.copy(resource_folder / "fake_python.sh", python)
        python.chmod(0o755)
    exe = tdd_dir / "tdd-venvs" / "tdd" / "bin" / "tdd-exe"
    shutil.copy(resource_folder / "fake_tdd_exe_defaults.sh", exe)
    exe.chmod(0o755)
    loader = tdd_dir / "tdd-source.sh"
    loader.write_text(shell.source_template(), encoding="utf-8")
    return tdd_dir, loader


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the POSIX loader; PowerShell's carries status in $_TDD_RC (known gap: "
    "Git Bash on Windows is not exercised)",
)
@pytest.mark.parametrize("config", ["none", "empty", "invalid"])
def test_a_set_e_script_runs_tdd_and_stops_only_on_a_failure(
    tmp_path, resource_folder, config
):
    """`tdd` in a `set -e` script: a call that succeeds lets it go on, one that
    fails stops it. Resolving the defaults returns 1 for "none apply" -- no
    <command>.toml, or one that sets nothing -- and that status, taken as a
    bare statement, used to end the calling script on the spot and without a
    word, before the command ran. An invalid file must be said before the stop,
    not lost to the assignment that captured it."""
    import os
    import shutil
    import subprocess

    tdd_dir, loader = _scratch_tdd_dir(tmp_path, resource_folder)
    word = {"none": "mytool", "empty": "mytool", "invalid": "badtool"}[config]
    if config != "none":
        (tdd_dir / f"{word}.toml").write_text("[options]\n", encoding="utf-8")
    calls = tmp_path / "calls"
    env = {k: v for k, v in os.environ.items() if not k.startswith("_TDD_")}
    env.update(
        TDD_DIR=str(tdd_dir),
        FAKE_TDD_EXE_CALLS=str(calls),
        FAKE_PYTHON=sys.executable,
        NO_COLOR="1",
    )
    for shell_bin in [s for s in ("bash", "zsh") if shutil.which(s)]:
        calls.unlink(missing_ok=True)
        done = subprocess.run(
            [shell_bin, resource_folder / "set_e_caller.sh", loader, word],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        said = (shell_bin, done.stdout, done.stderr)
        assert done.returncode != 0, said
        assert "after failure" not in done.stdout, said
        ran = calls.read_text().splitlines() if calls.exists() else []
        if config == "invalid":
            assert ran == [], said
            assert "invalid default options for badtool" in done.stderr, said
            assert "after ok" not in done.stdout, said
        else:
            assert ran == [f"{word} run", f"{word} fail"], said
            assert "after ok" in done.stdout, said
