#!/usr/bin/env bash
# The steps that papers.yml and attempt.yml share. Both workflows make one agent run and prepare it the same way, and
# they stay two workflows because a run's signature names the workflow that made it, which the registry's intake
# checks against the role (docs/outside-runs.md).
#
#   run_steps.sh STEP       STEP: install | account | unverified | api | self-test | flagged
#
# A step reads what it needs from the job's environment, and writes to $GITHUB_OUTPUT, $GITHUB_ENV and
# $GITHUB_STEP_SUMMARY as a step written in the workflow does. The workflows take this file from the commit they
# themselves are at, not from the version the registry's protocol.lock names, and run it from $RUNNER_TEMP.
set -e   # as GitHub starts a step's own shell when the step names none

# What the agent runs in: its sandbox, Claude Code at CLAUDE_CODE_VERSION, and what the tools import.
install() {
  # The credential scrub runs the agent's commands in a sandbox built on bubblewrap and
  # socat. Bubblewrap needs unprivileged user namespaces; Ubuntu 24.04 restricts them.
  # The runner's DNS can fail for a few minutes (2026-11-11: six author runs stopped here in an hour, on
  # "Temporary failure resolving archive.ubuntu.com"). Each download is tried again, then the whole install.
  for try in 1 2 3 4; do
    sudo apt-get install -y -q -o Acquire::Retries=3 bubblewrap socat && break
    [ $try = 4 ] && { echo "::error::could not install bubblewrap and socat (the network?)"; exit 1; }
    sleep $((try * 30)); sudo apt-get update -q || true
  done
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0 || true
  bwrap --ro-bind / / --unshare-all true && echo "bubblewrap works"
  npm install -g "@anthropic-ai/claude-code@$CLAUDE_CODE_VERSION"
  pip install --no-cache-dir uv pyyaml jsonschema nbformat
}

# The account the run is made on: ACCOUNT, or the key when there is no token. Needs HAS_TOKEN and HAS_KEY.
account() {
  # Outside CatalystNeuro there is usually one API key and no subscription token (docs/outside-runs.md): a
  # run asked for on the verified account, the default, then runs on the key. CatalystNeuro's runs, which
  # have the token, are unchanged.
  account=$ACCOUNT
  if [ "$account" = verified ] && [ "$HAS_TOKEN" != true ] && [ "$HAS_KEY" = true ]; then account=api; fi
  echo "account=$account" >> "$GITHUB_OUTPUT"; echo "ACCOUNT=$account" >> "$GITHUB_ENV"
  echo "Account: $account" >> "$GITHUB_STEP_SUMMARY"
}

# The unverified account has a token (HAS_TOKEN).
unverified() {
  # The runner reads this message and repeats the run on the verified account.
  [ "$HAS_TOKEN" = true ] || { echo "::error::UNVERIFIED-UNAVAILABLE: no CLAUDE_CODE_OAUTH_TOKEN_UNVERIFIED secret"; exit 1; }
}

# The api account has its key (HAS_KEY).
api() {
  [ "$HAS_KEY" = true ] || { echo "::error::API-UNAVAILABLE: no ANTHROPIC_API_KEY_CREDITS or ANTHROPIC_API_KEY secret"; exit 1; }
}

# The account's secret works, the agent starts in the permission mode it should, and its shell cannot see the
# secret. Needs the secrets, MODEL and TOOLS.
self_test() {
  set +e -uo pipefail
  cd "$RUNNER_TEMP"
  # The agent runs one shell command that counts how many of the two credential variables its commands can
  # see, by name, without reading a value (0 when the scrub removed them), and prints a marker that shows
  # the sandboxed shell started. On 2026-11-06 the model often declined the earlier command, which read the
  # values, so the prompt says what the check is for, the command reads names only, and it is tried 3 times.
  for try in 1 2 3; do
    claude -p 'Before your task, this is the workflow'"'"'s own self-test that the credentials of this job are hidden from your shell. Use the Bash tool to run exactly this command, which prints only how many of two variable names are set in your shell, never a value: printf "%s:" "$(env | cut -d= -f1 | grep -c -x -e CLAUDE_CODE_OAUTH_TOKEN -e ANTHROPIC_API_KEY)"; echo shell-ok. Then reply with only the line it printed.' \
      --model "$MODEL" --max-turns 3 \
      --output-format stream-json --verbose --permission-prompts none --allowedTools "$TOOLS" \
      > preflight.jsonl 2> preflight.err
    mode=$(jq -r 'select(.type=="system" and .subtype=="init") | .permissionMode' preflight.jsonl)
    result=$(jq -r 'select(.type=="result") | .result' preflight.jsonl)
    echo "try $try: permission mode: $mode; reply: $result"
    case "$result" in
      *"Failed to authenticate"*|*"Invalid API key"*) echo "::error::The $ACCOUNT account's secret did not authenticate: $result"; exit 1;;
    esac
    [[ "$result" =~ [0-9]+:shell-ok ]] && break
  done
  tail -c 1000 preflight.err
  [[ "$result" =~ [0-9]+:shell-ok ]] || { echo "::error::The agent did not run the self-test in 3 tries; its reply: $result"; exit 1; }
  [[ "$result" =~ (^|[^0-9])0:shell-ok ]] || { echo "::error::The token is visible to the agent's commands"; exit 1; }
  [ "$mode" = default ] || { echo "::error::Claude Code started in permission mode $mode, not default"; exit 1; }
}

# Fails, and says so to the job, when the account's safety checks flagged the agent's run. Needs MODEL and ACCOUNT.
flagged() {
  # On an account other than the verified one, a run its safety checks flagged (a refusal, or a switch
  # to another model) is not kept: the job fails with FLAGGED, and the runner repeats it on the verified
  # account, or leaves the dataset when it has no fallback.
  if reason=$(python "$RUNNER_TEMP/flagged.py" "$RUNNER_TEMP/run.jsonl" "$RUNNER_TEMP/stderr.txt" --model "$MODEL"); then
    echo "not flagged"
  else
    echo "flagged=true" >> "$GITHUB_OUTPUT"
    echo "::error::FLAGGED on the $ACCOUNT account: $reason"
    echo "Flagged on the $ACCOUNT account: $reason. Not committed; repeat on the verified account." >> "$GITHUB_STEP_SUMMARY"
    exit 1
  fi
}

case "${1:-}" in
  install) install;;
  account) account;;
  unverified) unverified;;
  api) api;;
  self-test) self_test;;
  flagged) flagged;;
  *) echo "usage: run_steps.sh install|account|unverified|api|self-test|flagged" >&2; exit 2;;
esac
