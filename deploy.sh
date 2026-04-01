#!/usr/bin/env bash
# =============================================================================
# One-Click Deploy: AG-UI + MCP Elicitation & Sampling Demo on AgentCore
# =============================================================================
#
# Usage:
#   ./deploy.sh              # Full deployment
#   ./deploy.sh --teardown   # Remove all resources
#
# Prerequisites:
#   - AWS CLI configured with appropriate credentials
#   - Python 3.12+ venv at ./venv with deps installed
#   - Node.js 18+ with npm
#   - Access to Bedrock AgentCore Runtime
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}"
echo "============================================================"
echo "  AG-UI + MCP Demo - One-Click Deployment"
echo "  (Elicitation & Sampling on AgentCore Runtime)"
echo "============================================================"
echo -e "${NC}"

# -------------------------------------------------------------------
# Check prerequisites
# -------------------------------------------------------------------
echo -e "${YELLOW}Checking prerequisites...${NC}"

command -v aws >/dev/null 2>&1 || { echo -e "${RED}AWS CLI not found. Install: https://aws.amazon.com/cli/${NC}"; exit 1; }
command -v node >/dev/null 2>&1 || { echo -e "${RED}Node.js not found. Install: https://nodejs.org/${NC}"; exit 1; }
command -v npm >/dev/null 2>&1 || { echo -e "${RED}npm not found.${NC}"; exit 1; }

# Use project venv
PYTHON="$SCRIPT_DIR/venv/bin/python"
if [ ! -f "$PYTHON" ]; then
    echo -e "${RED}Python venv not found at ./venv${NC}"
    echo "Create it first: python3 -m venv venv && source venv/bin/activate && pip install -r agent/requirements.txt -r mcp_server/requirements.txt pyyaml"
    exit 1
fi

# Verify AWS credentials
aws sts get-caller-identity >/dev/null 2>&1 || { echo -e "${RED}AWS credentials not configured. Run: aws configure${NC}"; exit 1; }

ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REGION=$("$PYTHON" -c "import yaml; c=yaml.safe_load(open('config.yaml')); print(c['project']['region'])" 2>/dev/null || echo "us-east-1")

echo -e "${GREEN}  AWS Account: ${ACCOUNT_ID}${NC}"
echo -e "${GREEN}  Region:      ${REGION}${NC}"
echo ""

# -------------------------------------------------------------------
# Check Python dependencies
# -------------------------------------------------------------------
echo -e "${YELLOW}Checking Python dependencies...${NC}"
"$PYTHON" -c "import boto3, yaml, bedrock_agentcore_starter_toolkit" 2>/dev/null || {
    echo "Installing missing Python dependencies into venv..."
    "$PYTHON" -m pip install -q pyyaml boto3 bedrock-agentcore bedrock-agentcore-starter-toolkit
}

# -------------------------------------------------------------------
# Clean up auto-generated files from previous runs
# -------------------------------------------------------------------
rm -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.dockerignore" "$SCRIPT_DIR/.bedrock_agentcore.yaml"

# -------------------------------------------------------------------
# Handle teardown
# -------------------------------------------------------------------
if [[ "${1:-}" == "--teardown" ]]; then
    echo -e "${YELLOW}Stopping local processes...${NC}"
    pkill -f "tsx src/server/copilotkit.ts" 2>/dev/null && echo "  Stopped CopilotKit Runtime" || true
    pkill -f "vite.*--port" 2>/dev/null && echo "  Stopped Frontend" || true
    pkill -f "Python main.py" 2>/dev/null && echo "  Stopped AG-UI Agent" || true
    pkill -f "Python server.py" 2>/dev/null && echo "  Stopped MCP Server" || true

    echo -e "${RED}Tearing down AWS resources...${NC}"
    "$PYTHON" scripts/deploy_all.py --teardown

    echo -e "${YELLOW}Cleaning up auto-generated files...${NC}"
    rm -f "$SCRIPT_DIR/Dockerfile" "$SCRIPT_DIR/.dockerignore"
    rm -f "$SCRIPT_DIR/.bedrock_agentcore.yaml"
    rm -f "$SCRIPT_DIR/.env.local"
    rm -f "$SCRIPT_DIR/frontend/.env"
    echo -e "${GREEN}Teardown complete.${NC}"
    exit 0
fi

# -------------------------------------------------------------------
# Run the deployment
# -------------------------------------------------------------------
"$PYTHON" scripts/deploy_all.py "$@"

# -------------------------------------------------------------------
# Install frontend dependencies
# -------------------------------------------------------------------
echo ""
echo -e "${YELLOW}Installing frontend dependencies...${NC}"
cd frontend
npm install --silent 2>/dev/null

echo ""
echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}  DEPLOYMENT SUCCESSFUL!${NC}"
echo -e "${GREEN}============================================================${NC}"
echo ""
# Read config for post-deploy instructions (cd back to project root first)
cd "$SCRIPT_DIR"
WEB_CLIENT_ID=$("$PYTHON" -c "
import boto3,yaml
cfg=yaml.safe_load(open('config.yaml'))
cf=boto3.client('cloudformation',region_name='${REGION}')
resp=cf.describe_stacks(StackName=cfg['project']['name']+'-infrastructure')
print(next(o['OutputValue'] for o in resp['Stacks'][0]['Outputs'] if o['OutputKey']=='WebClientId'))
" 2>/dev/null || echo "<WEB_CLIENT_ID>")
TEST_EMAIL=$("$PYTHON" -c "import yaml;print(yaml.safe_load(open('config.yaml'))['cognito']['test_user_email'])" 2>/dev/null || echo "testuser@example.com")
TEST_PASSWORD=$("$PYTHON" -c "import yaml;print(yaml.safe_load(open('config.yaml'))['cognito']['test_user_password'])" 2>/dev/null || echo "DemoPass123!")

echo -e "  To test the deployed agent:"
echo ""
echo -e "  1. Start CopilotKit Runtime + Frontend:"
echo -e "     ${BLUE}cd frontend${NC}"
echo -e "     ${BLUE}AGENT_URL=\$(grep VITE_AGENT_URL .env | cut -d= -f2-)  \\\\${NC}"
echo -e "     ${BLUE}BEARER_TOKEN=\$(aws cognito-idp initiate-auth \\\\${NC}"
echo -e "     ${BLUE}  --client-id ${WEB_CLIENT_ID} \\\\${NC}"
echo -e "     ${BLUE}  --auth-flow USER_PASSWORD_AUTH \\\\${NC}"
echo -e "     ${BLUE}  --auth-parameters USERNAME=${TEST_EMAIL},PASSWORD=${TEST_PASSWORD} \\\\${NC}"
echo -e "     ${BLUE}  --region ${REGION} --query AuthenticationResult.AccessToken --output text) \\\\${NC}"
echo -e "     ${BLUE}npx tsx src/server/copilotkit.ts &${NC}"
echo -e "     ${BLUE}npx vite --port 3001${NC}"
echo ""
echo -e "  2. Open: ${BLUE}http://localhost:3001${NC}"
echo ""
echo -e "  Demo commands:"
echo -e "    - 'Add \$50 for groceries'          ${YELLOW}(Direct MCP tool)${NC}"
echo -e "    - 'Add an expense interactively'  ${YELLOW}(MCP Elicitation)${NC}"
echo -e "    - 'Analyze my spending'            ${YELLOW}(MCP Sampling)${NC}"
echo -e "    - 'Show my balance'                ${YELLOW}(Direct MCP tool)${NC}"
echo ""
echo -e "  Teardown: ${RED}./deploy.sh --teardown${NC}"
echo ""
