# Route agent shell commands to the session's private Xvnc space when present.
if [ -z "${DISPLAY+x}" ]; then
  _t3os_key="${OPENCODE_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-}}}"
  if [ -n "$_t3os_key" ] && [ -r "/tmp/t3os-spaces/by-key/$_t3os_key" ]; then
    IFS= read -r _t3os_display < "/tmp/t3os-spaces/by-key/$_t3os_key"
    case "$_t3os_display" in
      :[0-9]*) export DISPLAY="$_t3os_display" ;;
    esac
  fi
  unset _t3os_key _t3os_display
fi
