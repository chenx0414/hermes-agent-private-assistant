#!/usr/bin/env bash
set -euo pipefail

# Hermes Personal Assistant Memory System - Install Script
# Sets up the personal assistant memory system on a fresh machine.

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()  { echo -e "${GREEN}[OK]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
err()  { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "============================================"
echo " Hermes Personal Assistant Memory Installer"
echo "============================================"
echo ""

# --- 1. Check Python ---
PYTHON=""
for cmd in python3.13 python3.12 python3.11 python3; do
    if command -v "$cmd" &>/dev/null; then
        VER=$("$cmd" --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
        MAJOR=$(echo "$VER" | cut -d. -f1)
        MINOR=$(echo "$VER" | cut -d. -f2)
        if [ "$MAJOR" -ge 3 ] && [ "$MINOR" -ge 11 ]; then
            PYTHON="$cmd"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    err "Python >= 3.11 required. Install with: brew install python@3.13"
fi
log "Python: $PYTHON ($($PYTHON --version))"

# --- 2. Create directories ---
mkdir -p "$HERMES_HOME"/{plugins/personal_assistant,logs,data,config}
log "Created Hermes home: $HERMES_HOME"

# --- 3. Install dependencies ---
if [ -f "$INSTALL_DIR/pyproject.toml" ]; then
    if command -v uv &>/dev/null; then
        log "Installing with uv..."
        cd "$INSTALL_DIR"
        uv sync --extra dev 2>&1 | tail -3
    else
        warn "uv not found, installing with pip..."
        $PYTHON -m pip install -e "$INSTALL_DIR[dev]" --quiet 2>&1 | tail -3
    fi
else
    warn "pyproject.toml not found at $INSTALL_DIR. Skipping package install."
    warn "Install manually: pip install -e <hermes-agent-dir>[dev]"
fi

# --- 4. Install plugin dependencies ---
log "Installing plugin dependencies..."
$PYTHON -m pip install anthropic --quiet 2>/dev/null || warn "anthropic SDK optional (for LLM extraction)"

# --- 5. Initialize database ---
DB_PATH="$HERMES_HOME/plugins/personal_assistant/profile.db"
log "Initializing database at $DB_PATH..."

$PYTHON - "$INSTALL_DIR" "$DB_PATH" "$HERMES_HOME" << 'PYEOF'
import sys, json
install_dir = sys.argv[1]
db_path = sys.argv[2]
hermes_home = sys.argv[3]
sys.path.insert(0, install_dir)
from plugins.memory.personal_assistant.provider import PersonalAssistantProvider
prov = PersonalAssistantProvider(storage_path=db_path)
prov.initialize(session_id='install-check', hermes_home=hermes_home, locale='zh')

# Verify initialization
cursor = prov._conn.execute("SELECT COUNT(*) as cnt FROM memory_categories")
count = cursor.fetchone()['cnt']
print(f'  Categories: {count}')

cursor = prov._conn.execute("SELECT COUNT(*) as cnt FROM assistant_personas")
count = cursor.fetchone()['cnt']
print(f'  Personas: {count}')

cursor = prov._conn.execute("SELECT COUNT(*) as cnt FROM app_users")
count = cursor.fetchone()['cnt']
print(f'  Users: {count}')

prov._conn.close()
print('Database initialized successfully.')
PYEOF

# --- 6. Configure environment ---
ENV_FILE="$HERMES_HOME/config/env"
if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" << 'ENVEOF'
# Hermes Personal Assistant Configuration
# Uncomment and set values as needed

# LLM Provider for semantic memory extraction
# Options: minimax, deepseek, ollama, none
# LLM_PROVIDER=none

# Minimax
# MINIMAX_API_KEY=your-key-here

# DeepSeek
# DEEPSEEK_API_KEY=your-key-here

# Embedding (enabled by default with fake provider for testing)
# HERMES_EMBEDDING_ENABLED=true
# HERMES_EMBEDDING_PROVIDER=fake

# Ollama (local)
# LLM_BASE_URL=http://localhost:11434
# LLM_MODEL=qwen2.5:7b
ENVEOF
    log "Created env template: $ENV_FILE"
fi

# --- 7. Verify ---
echo ""
echo "============================================"
log "Installation complete!"
echo ""
echo "  Hermes home: $HERMES_HOME"
echo "  Database:    $DB_PATH"
echo "  Config:      $ENV_FILE"
echo ""
echo "  Quick start:"
echo "    hermes personal_assistant list"
echo "    hermes personal_assistant persona list"
echo "    hermes personal_assistant stats"
echo ""
echo "  Enable LLM extraction:"
echo "    export LLM_PROVIDER=minimax"
echo "    export MINIMAX_API_KEY=your-key"
echo ""
echo "  Enable vector search:"
echo "    export HERMES_EMBEDDING_ENABLED=true"
echo "============================================"
