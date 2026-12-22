#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/researchbox"
mkdir -p "$BIN_DIR" "$STATE_DIR"

printf '%s\n' "$ROOT" > "$STATE_DIR/root"
cat > "$BIN_DIR/researchbox" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
ROOT_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/researchbox/root"
if [[ ! -f "$ROOT_FILE" ]]; then
  echo "ResearchBox is not installed. Run install.sh from the project directory." >&2
  exit 1
fi
ROOT="$(cat "$ROOT_FILE")"
if [[ ! -x "$ROOT/start.sh" ]]; then
  echo "ResearchBox project directory is unavailable: $ROOT" >&2
  echo "Run install.sh again from the new project directory." >&2
  exit 1
fi
exec "$ROOT/start.sh" "$@"
LAUNCHER
chmod +x "$BIN_DIR/researchbox"

cat > "$BIN_DIR/researchbox-cli" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
ROOT_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/researchbox/root"
if [[ ! -f "$ROOT_FILE" ]]; then
  echo "ResearchBox is not installed. Run install.sh from the project directory." >&2
  exit 1
fi
ROOT="$(cat "$ROOT_FILE")"
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "ResearchBox Python environment is unavailable. Run researchbox -Build first." >&2
  exit 1
fi
exec "$PYTHON" "$ROOT/researchbox_cli.py" "$@"
LAUNCHER
chmod +x "$BIN_DIR/researchbox-cli"

case ":${PATH}:" in
  *":$BIN_DIR:"*) ;;
  *)
    LINE="export PATH=\"$BIN_DIR:\$PATH\""
    for PROFILE in "$HOME/.zprofile" "$HOME/.bash_profile"; do
      touch "$PROFILE"
      grep -Fqx "$LINE" "$PROFILE" || printf '\n%s\n' "$LINE" >> "$PROFILE"
    done
    ;;
esac

echo "ResearchBox command installed."
echo "Open a new terminal, then run 'researchbox'."
echo "Use 'researchbox -Build' after changing frontend code."
echo "Agents can use 'researchbox-cli --help' to access the paper library and AI reader."
echo "Project: $ROOT"
