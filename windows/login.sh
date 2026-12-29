#!/bin/bash
set -eu
umask 077
export PATH="/usr/bin:/bin:$CODEX_INSTALL_DIR:$PATH"
export CODEX_HOME="$(cygpath -u "$CODEX_HOME")"
export SHELL=/bin/bash
exec /bin/bash --noprofile --norc -c "$SSH_ORIGINAL_COMMAND"
