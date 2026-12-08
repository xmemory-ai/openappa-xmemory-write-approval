#!/bin/sh
# Add the xmemory approval rules to an OpenAPPA deployment. Run with --help for usage.
set -eu

usage() {
  cat <<'USAGE'
Usage: ./install.sh write-always-ask                       [--config <file>]
       ./install.sh write-content-check [annotator]        [--config <file>]
       ./install.sh write-session-review [--rules <file>]  [--config <file>]
       ./install.sh uninstall                              [--config <file>]

  write-always-ask       a person approves every write
  write-content-check    an annotator decides each write: save, ask or block; other changes always ask
  write-session-review   writes from sessions that read internal data go to an AI reviewer or a person;
                         other changes always ask

Annotator (at most one; default: write-content-check/check_write.py):
  --annotator <file>             your script; copied next to the config
  --annotator-url <url>          your web service; https, or http on this machine
  --annotator-token-env <name>   variable holding the service's bearer token; starts with APPA_

  --rules <file>                 the AI reviewer's instructions as plain text, at most 512 characters;
                                 default: the hint in write-session-review/rules.toml
  --config <file>                default: ~/.config/appa/appa.toml
USAGE
}
die() { echo "install.sh: $*" >&2; exit 1; }

repo=$(cd "$(dirname "$0")" && pwd)
config=$HOME/.config/appa/appa.toml
mode= script= custom= url= token_env= rules= hint=

case ${1-} in
  write-always-ask | write-content-check | write-session-review | uninstall) mode=$1; shift ;;
  -h | --help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac
while [ $# -gt 0 ]; do
  case $1 in
    --annotator | --annotator-url | --annotator-token-env | --rules | --config) [ -n "${2-}" ] || die "$1 needs a value" ;;
    *) usage >&2; exit 2 ;;
  esac
  case $1 in
    --annotator) script=$2 ;;
    --annotator-url) url=$2 ;;
    --annotator-token-env) token_env=$2 ;;
    --rules) rules=$2 ;;
    --config) config=$2 ;;
  esac
  shift 2
done

[ "$mode" = write-content-check ] || [ -z "$script$url$token_env" ] || die "annotator options work only with write-content-check"
[ "$mode" = write-session-review ] || [ -z "$rules" ] || die "--rules works only with write-session-review"
if [ -n "$rules" ]; then
  [ -f "$rules" ] || die "no such file: $rules"
  hint=$(tr -s ' \t\r\n' '    ' <"$rules" | sed 's/^ //; s/ $//')
  [ -n "$hint" ] || die "$rules is empty"
  [ "$(printf '%s' "$hint" | wc -m)" -le 512 ] || die "$rules is longer than 512 characters, the most OpenAPPA accepts"
  hint=$(printf '%s' "$hint" | sed 's/\\/\\\\/g; s/"/\\"/g')
fi
[ -z "$script" ] || [ -z "$url" ] || die "use --annotator or --annotator-url, not both"
[ -z "$token_env" ] || [ -n "$url" ] || die "--annotator-token-env needs --annotator-url"
case $url in
  *[!A-Za-z0-9._~:/?#@!\&=%+,\;-]*) die "the URL has an unexpected character" ;;
  *@*) die "put credentials in --annotator-token-env, not in the URL" ;;
  '' | https://?* | http://127.0.0.1[:/]* | http://localhost[:/]*) ;;
  *) die "the URL must use https, or http on this machine" ;;
esac
case $token_env in
  '') ;;
  APPA_PROVIDER_* | *[!A-Z0-9_]*) die "bad token variable name: $token_env" ;;
  APPA_?*) eval "[ -n \"\${$token_env-}\" ]" || die "$token_env is not set" ;;
  *) die "the token variable name must start with APPA_" ;;
esac
if [ "$mode" = write-content-check ] && [ -z "$url" ]; then
  custom=$script
  script=${script:-$repo/write-content-check/check_write.py}
  [ -f "$script" ] || die "no such file: $script"
  case $script in
    *.py) command -v python3 >/dev/null || die "python3 is not installed" ;;
    *) [ -x "$script" ] || die "not executable: $script" ;;
  esac
fi
command -v appa >/dev/null || die "appa is not on PATH"
[ -f "$config" ] || die "no such file: $config"
[ ! -L "$config" ] || die "$config is a symlink; pass the real file with --config"
config=$(cd "$(dirname "$config")" && pwd)/$(basename "$config")
dir=$(dirname "$config")

begin="# >>> xmemory-write-approval (managed by install.sh)"
end="# <<< xmemory-write-approval"
new=$dir/.xmemory-write-approval.new.toml  # hidden, so an include wildcard skips it
installed_script=$dir/xmemory-write-check
saved=$dir/.xmemory-write-check.saved
staged=$dir/.xmemory-write-check.new
old_script= done=

for existing in "$installed_script" "$installed_script.py"; do
  [ ! -f "$existing" ] || old_script=$existing
done
cleanup() {
  if [ -z "$done" ] && [ -f "$saved" ]; then
    rm -f "$installed_script" "$installed_script.py"
    mv "$saved" "$old_script"
  elif [ -z "$done" ] && [ -z "$old_script" ]; then
    rm -f "$installed_script" "$installed_script.py"
  fi
  rm -f "$new" "$saved" "$staged"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
[ -z "$old_script" ] || cp -p "$old_script" "$saved"

starts=$(grep -cxF "$begin" "$config" || true)
ends=$(grep -cxF "$end" "$config" || true)
[ "$starts" = "$ends" ] && [ "$starts" -le 1 ] || die "the managed block in $config is damaged; fix it by hand"
cp -p "$config" "$new"
awk -v b="$begin" -v e="$end" '$0 == b { skip = 1 } !skip { print } $0 == e { skip = 0 }' "$config" | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}' >"$new"

if [ "$mode" != uninstall ]; then
  if grep -v '^ *#' "$new" | grep -q '"xmemory-write-approval\.toml"'; then
    die "remove \"xmemory-write-approval.toml\" from include in $config; the installer adds its rules directly"
  fi
  grep -q 'batteries/xmemory/appa\.toml' "$new" || die "install the battery first: appa battery install xmemory --server <name>"
  {
    printf '\n%s\n' "$begin"
    if [ "$mode" = write-always-ask ]; then
      sed 1,3d "$repo/write-always-ask/rules.toml"
    elif [ "$mode" = write-session-review ]; then
      sed 1,3d "$repo/write-session-review/rules.toml" |
        HINT=$hint awk 'ENVIRON["HINT"] != "" && /^hint = / { print "hint = \"" ENVIRON["HINT"] "\""; next } { print }'
      echo
      awk 'BEGIN { RS = ""; ORS = "\n\n" } NR > 1 && !/name = "mcp\/xmemory\/write(_async)?"/' "$repo/write-always-ask/rules.toml"
      echo "[externals.authorities.xmemory-write-reviewer]"
      echo 'builtin = "claude-code"  # or "llm" with an [externals.llm] section'
    else
      sed 1,3d "$repo/write-content-check/rules.toml"
      echo
      awk 'BEGIN { RS = ""; ORS = "\n\n" } NR > 1 && !/name = "mcp\/xmemory\/write(_async)?"/' "$repo/write-always-ask/rules.toml"
      echo "[externals.annotators.xmemory-write-content]"
      if [ -n "$url" ]; then
        echo "url = \"$url\""
        [ -z "$token_env" ] || echo "token_env = \"$token_env\""
      else
        cp "$script" "$staged"
        rm -f "$installed_script" "$installed_script.py"
        case $script in
          *.py) cp "$staged" "$installed_script.py"; echo 'command = ["python3", "xmemory-write-check.py"]' ;;
          *) cp "$staged" "$installed_script"; chmod u+x "$installed_script"; echo 'command = ["./xmemory-write-check"]' ;;
        esac
      fi
    fi
    echo "$end"
  } >>"$new"

  if [ "$mode" = write-always-ask ]; then
    appa replay --config "$new" "$repo/write-always-ask/tests/writes.appa" || die "the checks failed; nothing was installed"
  elif [ "$mode" = write-session-review ]; then
    appa replay --config "$new" "$repo/write-session-review/check.appa" "$repo/tests/other-tools.appa" || die "the checks failed; nothing was installed"
  else
    answers=$(appa runtime annotate --config "$new" <"$repo/write-content-check/samples.jsonl") || die "the annotator check failed; nothing was installed"
    total=$(grep -c . "$repo/write-content-check/samples.jsonl")
    ok=$(printf '%s\n' "$answers" | grep -c '"outcome": *"answer"' || true)
    [ "$ok" = "$total" ] || { printf '%s\n' "$answers" >&2; die "the annotator answered $ok of $total sample calls correctly formatted; nothing was installed"; }
    appa replay --config "$new" "$repo/tests/other-tools.appa" || die "the checks failed; nothing was installed"
    if [ -z "$url$custom" ]; then
      appa replay --config "$new" "$repo/write-content-check/tests/content.appa" || die "the checks failed; nothing was installed"
    else
      echo "Note: your annotator's answer format is checked. Its decisions are not: test them yourself."
    fi
  fi
fi

[ "$starts" = 1 ] || cp -p "$config" "$config.before-xmemory"
mv "$new" "$config"
done=1
if [ "$mode" != write-content-check ] || [ -n "$url" ]; then
  rm -f "$installed_script" "$installed_script.py"
fi
echo "Done: $mode in $config. Start a new clappa session to use it."
