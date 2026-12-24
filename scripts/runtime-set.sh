# Sourced by package-release.sh and build-live.sh. Sets, from runtime-set.txt:
#   RUNTIME_INCLUDES  space-separated paths
#   RUNTIME_EXCLUDES  space-separated paths
_rs="$(dirname "$0")/runtime-set.txt"
RUNTIME_INCLUDES="$(awk '$1=="include"{printf "%s ", $2}' "$_rs")"
RUNTIME_EXCLUDES="$(awk '$1=="exclude"{printf "%s ", $2}' "$_rs")"
# Emit the exclude list as git pathspecs (":!path"), one per line.
runtime_pathspec_excludes() { for p in $RUNTIME_EXCLUDES; do printf ':!%s\n' "$p"; done; }
