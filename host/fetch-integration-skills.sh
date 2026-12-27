#!/bin/bash
# Fetch the openQA skills of the integration mode into skills-integration/
# at pinned commits (host/build-image.sh calls it; the Containerfile copies
# the directory next to skills/). Override the pins in enabler.conf:
#   OPENQA_AGNOSTIC_SKILL_GIT / _REF   OPENQA_SKILL_GIT / _REF
# The directory names must equal the skills' frontmatter names.
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$here"
AG_GIT=${OPENQA_AGNOSTIC_SKILL_GIT:-https://github.com/os-autoinst/openqa-agnostic-skill}
AG_REF=${OPENQA_AGNOSTIC_SKILL_REF:-0139744af61efcfca02d28de54fc877244931182}
OQ_GIT=${OPENQA_SKILL_GIT:-https://github.com/os-autoinst/openQA-skill}
OQ_REF=${OPENQA_SKILL_REF:-bbc3c62449603e5e8a967ef0e4ff19806af2bc9d}
out=skills-integration
tmp=$(mktemp -d /tmp/opencode-skills.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
fetch() {  # url ref dir
  git -c advice.detachedHead=false clone -q "$1" "$3"
  git -C "$3" checkout -q "$2"
  echo "$1 $(git -C "$3" rev-parse HEAD)"
}
prov=$(fetch "$AG_GIT" "$AG_REF" "$tmp/ag"; fetch "$OQ_GIT" "$OQ_REF" "$tmp/oq")
rm -rf "$out.new"
mkdir -p "$out.new/openqa-agnostic" "$out.new/openqa"
cp -a "$tmp/ag/SKILL.md" "$tmp/ag/examples" "$out.new/openqa-agnostic/"
cp -a "$tmp/oq/skills/openqa/." "$out.new/openqa/"
[ -e "$tmp/oq/LICENSE" ] && cp "$tmp/oq/LICENSE" "$out.new/openqa/LICENSE"
grep -q '^name: openqa-agnostic$' "$out.new/openqa-agnostic/SKILL.md"
grep -q '^name: openqa$' "$out.new/openqa/SKILL.md"
printf '%s\n' "$prov" > "$out.new/PROVENANCE.integration"
rm -rf "$out"
mv "$out.new" "$out"
echo "fetched integration skills into $out:"
cat "$out/PROVENANCE.integration"
