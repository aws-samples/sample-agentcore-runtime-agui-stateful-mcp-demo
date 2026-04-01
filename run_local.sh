#!/usr/bin/env bash
# =============================================================================
# Local testing: runs MCP server, AG-UI agent, and frontend together.
#
# Uses the project-root venv/ for both Python components.
# Uses Cognito OAuth for authentication (same as deployed mode).
#
# Requires:
#   - AWS credentials configured (for Cognito token + Bedrock model access)
#   - Node.js 18+ / npm
#   - Pre-created venv/ at project root with all deps installed
#
# Usage:
#   ./run_local.sh                # Start all 3 components
#   ./run_local.sh setup          # Only deploy Cognito infra, don't start
#   ./run_local.sh server         # MCP server only (port 8000)
#   ./run_local.sh agent          # AG-UI agent only (port 8080)
#   ./run_local.sh frontend       # Frontend only (port 3000)
# =============================================================================

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV="$SCRIPT_DIR/venv"
PYTHON="$VENV/bin/python"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

# Check venv exists
if [ ! -f "$PYTHON" ]; then
    echo -e "${RED}venv not found at $VENV${NC}"
    echo "Create it first:  python3 -m venv venv && source venv/bin/activate && pip install -r agent/requirements.txt -r mcp_server/requirements.txt"
    exit 1
fi

# ---------------------------------------------------------------------------
# Configuration (edit config.yaml to change region/project name)
# ---------------------------------------------------------------------------
PROJECT_NAME=$("$PYTHON" -c "import yaml; print(yaml.safe_load(open('config.yaml'))['project']['name'])")
REGION=$("$PYTHON" -c "import yaml; print(yaml.safe_load(open('config.yaml'))['project']['region'])")
MODEL_ID=$("$PYTHON" -c "import yaml; print(yaml.safe_load(open('config.yaml'))['model']['model_id'])")
TEST_EMAIL=$("$PYTHON" -c "import yaml; print(yaml.safe_load(open('config.yaml'))['cognito']['test_user_email'])")
TEST_PASSWORD=$("$PYTHON" -c "import yaml; print(yaml.safe_load(open('config.yaml'))['cognito']['test_user_password'])")

STACK_NAME="${PROJECT_NAME}-infrastructure"
MCP_SERVER_PORT=8000
AGENT_PORT=8081
COPILOTKIT_PORT=4000
FRONTEND_PORT=3001

ENV_FILE="$SCRIPT_DIR/.env.local"

# ---------------------------------------------------------------------------
# Setup: Cognito infrastructure (CloudFormation)
# ---------------------------------------------------------------------------
setup_cognito() {
    echo -e "${YELLOW}Checking Cognito infrastructure...${NC}"

    STACK_STATUS=$(aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" \
        --query 'Stacks[0].StackStatus' \
        --output text 2>/dev/null || echo "DOES_NOT_EXIST")

    if [[ "$STACK_STATUS" == *"COMPLETE"* && "$STACK_STATUS" != "ROLLBACK_COMPLETE" ]]; then
        echo -e "  Stack ${GREEN}${STACK_NAME}${NC} already exists (${STACK_STATUS})."
    else
        echo "  Deploying CloudFormation stack: $STACK_NAME"
        aws cloudformation deploy \
            --template-file infrastructure/template.yaml \
            --stack-name "$STACK_NAME" \
            --region "$REGION" \
            --parameter-overrides \
                ProjectName="$PROJECT_NAME" \
                TestUserEmail="$TEST_EMAIL" \
                TestUserPassword="$TEST_PASSWORD" \
            --capabilities CAPABILITY_NAMED_IAM \
            --no-fail-on-empty-changeset
        echo -e "  ${GREEN}Stack deployed.${NC}"
    fi

    # Read outputs
    OUTPUTS=$(aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" \
        --query 'Stacks[0].Outputs' \
        --output json)

    USER_POOL_ID=$(echo "$OUTPUTS" | "$PYTHON" -c "import sys,json; print(next(o['OutputValue'] for o in json.load(sys.stdin) if o['OutputKey']=='UserPoolId'))")
    MACHINE_CLIENT_ID=$(echo "$OUTPUTS" | "$PYTHON" -c "import sys,json; print(next(o['OutputValue'] for o in json.load(sys.stdin) if o['OutputKey']=='MachineClientId'))")
    WEB_CLIENT_ID=$(echo "$OUTPUTS" | "$PYTHON" -c "import sys,json; print(next(o['OutputValue'] for o in json.load(sys.stdin) if o['OutputKey']=='WebClientId'))")
    TOKEN_URL=$(echo "$OUTPUTS" | "$PYTHON" -c "import sys,json; print(next(o['OutputValue'] for o in json.load(sys.stdin) if o['OutputKey']=='TokenUrl'))")
    DISCOVERY_URL=$(echo "$OUTPUTS" | "$PYTHON" -c "import sys,json; print(next(o['OutputValue'] for o in json.load(sys.stdin) if o['OutputKey']=='DiscoveryUrl'))")

    # Get machine client secret
    MACHINE_CLIENT_SECRET=$(aws cognito-idp describe-user-pool-client \
        --user-pool-id "$USER_POOL_ID" \
        --client-id "$MACHINE_CLIENT_ID" \
        --region "$REGION" \
        --query 'UserPoolClient.ClientSecret' \
        --output text)

    # Create test user (ignore if exists)
    echo "  Ensuring test user exists..."
    aws cognito-idp admin-create-user \
        --user-pool-id "$USER_POOL_ID" \
        --username "$TEST_EMAIL" \
        --user-attributes Name=email,Value="$TEST_EMAIL" \
        --message-action SUPPRESS \
        --region "$REGION" 2>/dev/null || true

    aws cognito-idp admin-set-user-password \
        --user-pool-id "$USER_POOL_ID" \
        --username "$TEST_EMAIL" \
        --password "$TEST_PASSWORD" \
        --permanent \
        --region "$REGION" 2>/dev/null || true

    # Get user bearer token (for frontend -> agent auth)
    BEARER_TOKEN=$(aws cognito-idp initiate-auth \
        --client-id "$WEB_CLIENT_ID" \
        --auth-flow USER_PASSWORD_AUTH \
        --auth-parameters USERNAME="$TEST_EMAIL",PASSWORD="$TEST_PASSWORD" \
        --region "$REGION" \
        --query 'AuthenticationResult.AccessToken' \
        --output text)

    # Write .env.local
    cat > "$ENV_FILE" <<ENVEOF
# Auto-generated by run_local.sh
AWS_REGION=$REGION
MODEL_ID=$MODEL_ID
USER_POOL_ID=$USER_POOL_ID
MACHINE_CLIENT_ID=$MACHINE_CLIENT_ID
MACHINE_CLIENT_SECRET=$MACHINE_CLIENT_SECRET
WEB_CLIENT_ID=$WEB_CLIENT_ID
TOKEN_URL=$TOKEN_URL
DISCOVERY_URL=$DISCOVERY_URL
BEARER_TOKEN=$BEARER_TOKEN
COGNITO_SCOPE=${PROJECT_NAME}-api/invoke
ENVEOF

    echo -e "  ${GREEN}Cognito ready. Credentials written to .env.local${NC}"
}

# ---------------------------------------------------------------------------
# Load env
# ---------------------------------------------------------------------------
load_env() {
    if [ ! -f "$ENV_FILE" ]; then
        echo -e "${RED}.env.local not found. Run: ./run_local.sh setup${NC}"
        exit 1
    fi
    set -a; source "$ENV_FILE"; set +a
}

# ---------------------------------------------------------------------------
# Start components
# ---------------------------------------------------------------------------
cleanup() {
    echo ""
    echo "Shutting down..."
    kill $(jobs -p) 2>/dev/null || true
    wait 2>/dev/null || true
    echo "Done."
}
trap cleanup EXIT

start_server() {
    load_env
    echo -e "${BLUE}[MCP Server]${NC} Starting on port $MCP_SERVER_PORT..."
    cd "$SCRIPT_DIR/mcp_server"
    "$PYTHON" server.py &
}

start_agent() {
    load_env
    echo -e "${BLUE}[AG-UI Agent]${NC} Starting on port $AGENT_PORT..."
    cd "$SCRIPT_DIR/agent"

    # In local mode, agent connects directly to MCP server (no Gateway)
    GATEWAY_MCP_URL="http://localhost:${MCP_SERVER_PORT}/mcp" \
    COGNITO_TOKEN_URL="$TOKEN_URL" \
    COGNITO_CLIENT_ID="$MACHINE_CLIENT_ID" \
    COGNITO_CLIENT_SECRET="$MACHINE_CLIENT_SECRET" \
    COGNITO_SCOPE="${PROJECT_NAME}-api/invoke" \
    AGENT_PORT="$AGENT_PORT" \
    "$PYTHON" main.py &
}

start_runtime() {
    load_env
    echo -e "${BLUE}[CopilotKit Runtime]${NC} Starting on port $COPILOTKIT_PORT..."
    cd "$SCRIPT_DIR/frontend"
    AGENT_URL="http://localhost:${AGENT_PORT}" \
    COPILOTKIT_PORT="$COPILOTKIT_PORT" \
    npx tsx src/server/copilotkit.ts &
}

start_frontend() {
    load_env
    echo -e "${BLUE}[Frontend]${NC} Starting on port $FRONTEND_PORT..."
    cd "$SCRIPT_DIR/frontend"

    cat > .env <<FEOF
VITE_COPILOTKIT_URL=http://localhost:${COPILOTKIT_PORT}/api/copilotkit
FEOF

    npx vite --port "$FRONTEND_PORT" &
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
COMPONENT="${1:-all}"

case "$COMPONENT" in
    setup)
        setup_cognito
        echo ""
        echo -e "${GREEN}Setup complete! Run ./run_local.sh to start.${NC}"
        ;;
    server)
        start_server; wait ;;
    agent)
        start_agent; wait ;;
    frontend)
        start_frontend; wait ;;
    all)
        # Auto-setup Cognito if needed
        if [ ! -f "$ENV_FILE" ]; then
            setup_cognito
        fi

        # Install frontend deps if needed
        if [ ! -d "$SCRIPT_DIR/frontend/node_modules" ]; then
            echo -e "${YELLOW}Installing frontend dependencies...${NC}"
            cd "$SCRIPT_DIR/frontend" && npm install --silent
            cd "$SCRIPT_DIR"
        fi

        start_server
        sleep 2
        start_agent
        sleep 2
        start_runtime
        sleep 2
        start_frontend

        echo ""
        echo -e "${GREEN}============================================${NC}"
        echo -e "${GREEN}  All components running!${NC}"
        echo -e "${GREEN}============================================${NC}"
        echo -e "  MCP Server:         ${BLUE}http://localhost:${MCP_SERVER_PORT}${NC}"
        echo -e "  AG-UI Agent:        ${BLUE}http://localhost:${AGENT_PORT}${NC}"
        echo -e "  CopilotKit Runtime: ${BLUE}http://localhost:${COPILOTKIT_PORT}${NC}"
        echo -e "  Frontend:           ${BLUE}http://localhost:${FRONTEND_PORT}${NC}"
        echo ""
        echo -e "  Auth: Cognito OAuth"
        echo -e "  Press Ctrl+C to stop all."
        wait
        ;;
    *)
        echo "Usage: $0 [setup|server|agent|frontend|all]"
        exit 1
        ;;
esac
