#!/usr/bin/env zsh
emulate -L zsh
setopt err_exit no_unset pipe_fail

ROOT=${0:A:h}
UI=$ROOT/dashboard
BFF_PORT=${COTRAL_DASHBOARD_PORT:-8765}
UI_PORT=4200

usage="usage: ./start.sh [--prod] [--run runs/<RUN>] [--port N] [--bff-port N] [--no-router] [BFF options]
  dev: BFF on :8765 and the Angular dev server on :4200 (/api proxied); --prod: build the app, the BFF serves it
  --run falls back to \$COTRAL_DASHBOARD_RUN, then runs/default; --no-router shows the run without hosting the router
  the AI agents are set from the dashboard; other options (--concurrency, --host) go to cotral_dashboard serve"

mode=dev
if [[ ${1:-} == --prod ]]; then mode=prod; shift; fi
if [[ ${1:-} == (-h|--help) ]]; then print -r -- $usage; exit 0; fi

log() { print -P "%B[start]%b $*" }
die() { print -P "%F{red}[start]%f $*" >&2; exit 1 }

typeset -a bff_args
while (( $# )); do
  case $1 in
    -h|--help) print -r -- $usage; exit 0 ;;
    --run) (( $# > 1 )) || die "--run needs a run directory, e.g. --run runs/<RUN>"
           export COTRAL_DASHBOARD_RUN=$2; shift 2 ;;
    --run=*) export COTRAL_DASHBOARD_RUN=${1#--run=}; shift ;;
    --port|--bff-port)
           (( $# > 1 )) && [[ $2 == <1-65535> ]] || die "$1 needs a port number"
           if [[ $1 == --bff-port || $mode == prod ]]; then BFF_PORT=$2; else UI_PORT=$2; fi
           shift 2 ;;
    --port=*|--bff-port=*)
           value=${1#*=}; [[ $value == <1-65535> ]] || die "${1%%=*} needs a port number"
           if [[ $1 == --bff-port=* || $mode == prod ]]; then BFF_PORT=$value; else UI_PORT=$value; fi
           shift ;;
    *) bff_args+=($1); shift ;;
  esac
done
export COTRAL_DASHBOARD_RUN=${COTRAL_DASHBOARD_RUN:-runs/default}
run_dir=$COTRAL_DASHBOARD_RUN; [[ $run_dir == /* ]] || run_dir=$ROOT/$run_dir
if (( ${bff_args[(I)--no-router]} )); then
  [[ -f $run_dir/run.sqlite ]] || die "no run at $run_dir (missing run.sqlite)"
fi

(( $+commands[uv] )) || die "uv is not installed (https://docs.astral.sh/uv/)"
(( $+commands[fnm] )) || die "fnm is not installed (brew install fnm)"

port_free() { ! lsof -iTCP:$1 -sTCP:LISTEN -t >/dev/null 2>&1 }
port_free $BFF_PORT || die "port $BFF_PORT is already in use"
[[ $mode == prod ]] || port_free $UI_PORT || die "port $UI_PORT is already in use"

log "Python dependencies"
uv sync --quiet --inexact --extra dashboard --project $ROOT

log "Node $(<$UI/.node-version) via fnm"
eval "$(fnm env --shell zsh)"
cd $UI
fnm use --install-if-missing --silent-if-unchanged
if [[ ! -f node_modules/.package-lock.json || package-lock.json -nt node_modules/.package-lock.json ]]; then
  log "npm ci"
  npm ci --no-audit --no-fund
fi

typeset -a pids
cleanup() {
  trap - INT TERM EXIT
  (( ${#pids} )) && kill $pids 2>/dev/null
  wait 2>/dev/null
  return 0
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

serve_bff() {
  (cd $ROOT && exec $ROOT/.venv/bin/python -m cotral_dashboard serve --run $COTRAL_DASHBOARD_RUN --port $BFF_PORT "${bff_args[@]}") &
  local bff_pid=$!
  pids+=($bff_pid)
  repeat 240; do
    curl -fs http://127.0.0.1:$BFF_PORT/api/health >/dev/null 2>&1 && return 0
    kill -0 $bff_pid 2>/dev/null || die "the BFF exited during startup"
    sleep 0.5
  done
  die "the BFF did not become healthy on :$BFF_PORT"
}

if [[ $mode == prod ]]; then
  log "Building the web app"
  npm run build
  serve_bff
  log "Dashboard at http://127.0.0.1:$BFF_PORT  (API docs: /docs)"
  wait $pids[1]
else
  serve_bff
  log "BFF at http://127.0.0.1:$BFF_PORT  (API docs: /docs)"
  log "Web app at http://127.0.0.1:$UI_PORT"
  proxy=$(mktemp -t cotral-proxy).json
  print -r -- "{\"/api\": {\"target\": \"http://127.0.0.1:$BFF_PORT\", \"secure\": false, \"changeOrigin\": false}}" > $proxy
  npm start -- --host 127.0.0.1 --port $UI_PORT --proxy-config $proxy </dev/null &
  pids+=($!)
  while kill -0 $pids[1] 2>/dev/null && kill -0 $pids[2] 2>/dev/null; do sleep 1; done
  log "a process exited, stopping"
fi
