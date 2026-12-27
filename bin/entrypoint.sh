#!/bin/bash
# Install runtime credentials from podman secrets, then run the
# orchestrator (or a shell / command for debugging).
set -euo pipefail

: "${OBS_USER:?OBS_USER must be set (host/run.sh passes it from enabler.conf)}"
: "${GIT_NAME:?GIT_NAME must be set}" "${GIT_EMAIL:?GIT_EMAIL must be set}"
: "${IBS_API:?IBS_API must be set (internal build service API URL)}"
: "${IBS_GITEA:?IBS_GITEA must be set (internal Gitea host)}"
: "${IBS_TEA_LOGIN:?IBS_TEA_LOGIN must be set (tea login name of IBS_GITEA)}"
: "${OBS_TEA_LOGIN:=opensuse}"
export OBS_TEA_LOGIN

S=/run/secrets
need() { [ -r "$S/$1" ] || { echo "missing podman secret $1" >&2; exit 64; }; }
for s in te_oscrc te_ssh_ibs te_ssh_ibs_gitea te_ssh_obs_gitea te_tea_config \
         te_opencode_providers te_vertex_adc te_ibs_gitea_token te_bugzilla_key; do need "$s"; done
# The integration mode also writes to GitHub and clones openQA jobs.
if [ "${ENABLER_MODE:-unit}" = integration ]; then
  for s in te_github_token te_openqa_client; do need "$s"; done
  : "${GH_USER:?GH_USER must be set (the GitHub fork owner)}"
fi

umask 077
mkdir -p ~/.config/osc ~/.ssh ~/.config/tea ~/.config/gcloud ~/.config/opencode \
         ~/.config/enabler /work/osbuild-cache /work/buildroot
install -m 600 "$S/te_oscrc" ~/.config/osc/oscrc
install -m 600 "$S/te_ssh_ibs" ~/.ssh/id_ibs_api
install -m 600 "$S/te_ssh_ibs_gitea" ~/.ssh/id_ibs_gitea
install -m 600 "$S/te_ssh_obs_gitea" ~/.ssh/id_obs_gitea
ssh-keygen -y -f ~/.ssh/id_ibs_api > ~/.ssh/id_ibs_api.pub
ssh-keygen -y -f ~/.ssh/id_ibs_gitea > ~/.ssh/id_ibs_gitea.pub
install -m 600 "$S/te_tea_config" ~/.config/tea/config.yml
install -m 600 "$S/te_vertex_adc" ~/.config/gcloud/application_default_credentials.json
install -m 600 "$S/te_ibs_gitea_token" ~/.config/enabler/ibs_gitea.token
install -m 600 "$S/te_bugzilla_key" ~/.config/enabler/bugzilla.key
if [ "${ENABLER_MODE:-unit}" = integration ]; then
  mkdir -p ~/.config/openqa
  install -m 600 "$S/te_github_token" ~/.config/enabler/github.token
  install -m 600 "$S/te_openqa_client" ~/.config/openqa/client.conf
fi

# Bedrock: the host refresher keeps the role credentials current in a
# read-only mount; credential_process rereads them whenever they expire.
if [ -r /run/aws-bedrock/creds.json ]; then
  mkdir -p ~/.aws
  printf '[profile bedrock]\nregion = %s\ncredential_process = cat /run/aws-bedrock/creds.json\n' \
    "${AWS_REGION:-eu-central-1}" > ~/.aws/config
  chmod 600 ~/.aws/config
  # The provider names the profile, but the SDK only reads it when selected.
  export AWS_PROFILE=bedrock AWS_SDK_LOAD_CONFIG=1
fi

cat > ~/.ssh/config <<EOF
Host $IBS_GITEA
    User gitea
    IdentityFile ~/.ssh/id_ibs_gitea
    IdentitiesOnly yes
Host src.opensuse.org
    User gitea
    IdentityFile ~/.ssh/id_obs_gitea
    IdentitiesOnly yes
Host *
    StrictHostKeyChecking accept-new
    BatchMode yes
    ServerAliveInterval 30
EOF
chmod 600 ~/.ssh/config

git config --global user.name "$GIT_NAME"
git config --global user.email "$GIT_EMAIL"
git config --global init.defaultBranch main
git config --global advice.detachedHead false

python3 /opt/enabler/bin/make_opencode_config.py "$S/te_opencode_providers" \
    > ~/.config/opencode/opencode.json

# AGENTS.md, the master prompt and the lessons may use @PLACEHOLDERS@ for
# the deployment-specific values; render them for this deployment.
render() {
  sed -e "s|@OBS_USER@|$OBS_USER|g" -e "s|@IBS_API@|$IBS_API|g" \
      -e "s|@IBS_GITEA@|$IBS_GITEA|g" -e "s|@IBS_TEA_LOGIN@|$IBS_TEA_LOGIN|g" \
      -e "s|@OBS_TEA_LOGIN@|$OBS_TEA_LOGIN|g" -e "s|@GH_USER@|${GH_USER:-$OBS_USER}|g" \
      -e "s|@GIT_NAME@|$GIT_NAME|g" -e "s|@GIT_EMAIL@|$GIT_EMAIL|g" "$1"
}
# The mode picks the rules, the master prompt and the lessons: the unit
# test enabler's files are in /opt/enabler/agent, the functional-test
# mode's in /opt/enabler/agent/functional. A run sees only its own set.
export ENABLER_MODE=${ENABLER_MODE:-unit}
case $ENABLER_MODE in
  unit) src=/opt/enabler/agent; rules=$src/AGENTS.md ;;
  functional) src=/opt/enabler/agent/functional; rules=$src/AGENTS.md ;;
  integration) src=/opt/enabler/agent/integration; rules=$src/AGENTS.md ;;
  *) echo "ENABLER_MODE must be unit, functional or integration, not $ENABLER_MODE" >&2; exit 64 ;;
esac
A=~/.config/enabler/agent
mkdir -p "$A/prompts" "$A/lessons"
render "$rules" > ~/.config/opencode/AGENTS.md
for f in "$src"/prompts/*.md "$src"/lessons/*.md; do
  [ -e "$f" ] && render "$f" > "$A/$(basename "$(dirname "$f")")/$(basename "$f")"
done
export ENABLER_AGENT_DIR=$A

# Nothing may prompt: git, ssh, pagers and editors run non-interactively.
export GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false SSH_ASKPASS=/bin/false \
       GIT_PAGER=cat PAGER=cat EDITOR=true VISUAL=true GIT_EDITOR=true \
       OSC_PAGER=cat DEBIAN_FRONTEND=noninteractive
git config --global core.pager cat
git config --global credential.helper ""

# Guard wrappers (submission gates) come first in PATH.
export PATH=/opt/enabler/guard:/opt/enabler/bin:$PATH
umask 022

# The integration mode's package runs have their own driver; its tasks
# (curate) go through orchestrate.py like the other modes.
driver=/opt/enabler/bin/orchestrate.py
if [ "$ENABLER_MODE" = integration ] && ! printf '%s\n' "$@" | grep -qx -- --task; then
  driver=/opt/enabler/bin/integrate.py
fi
case "${1:-run}" in
  shell) exec bash -l ;;
  exec) shift; exec "$@" ;;
  run) shift || true; exec python3 "$driver" "$@" ;;
  *) exec python3 "$driver" "$@" ;;
esac
