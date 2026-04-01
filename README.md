# AG-UI + MCP Elicitation & Sampling Demo on AgentCore

A sample solution demonstrating **AG-UI** (CopilotKit frontend) with **MCP Elicitation** and **MCP Sampling**, deployable locally for development or to **Amazon Bedrock AgentCore Runtime** for production.

See [docs/architecture-local.md](docs/architecture-local.md) and [docs/architecture-agentcore.md](docs/architecture-agentcore.md) for detailed architecture diagrams.

## Key Features Demonstrated

| Feature | Description | MCP Method |
|---------|-------------|------------|
| **MCP Elicitation** | Server asks the client for user input step-by-step (`ctx.elicit()`) | `elicitation/create` |
| **MCP Sampling** | Server delegates LLM inference to the client (`ctx.sample()`) | `sampling/createMessage` |
| **AG-UI Streaming** | Real-time chat with tool card rendering via CopilotKit | AG-UI SSE protocol |
| **Cognito OAuth2** | JWT-based auth for all service-to-service communication | OIDC / OAuth2 |

## Project Structure

```
ac-runtime-agui-demo/
+-- config.yaml                       # Deployment configuration
+-- deploy.sh                         # One-click AWS deploy + teardown
+-- run_local.sh                      # Local development launcher
+-- infrastructure/
|   +-- template.yaml                 # CloudFormation (Cognito, DynamoDB, IAM)
+-- mcp_server/
|   +-- server.py                     # MCP server (Elicitation + Sampling)
|   +-- dynamo_utils.py               # In-memory DB / DynamoDB backend
+-- agent/
|   +-- main.py                       # AG-UI agent (Strands + MCP client)
|   +-- mcp_tools.py                  # MCP client utilities + OAuth
+-- frontend/
|   +-- src/App.tsx                   # CopilotKit chat + tool rendering
|   +-- src/server/copilotkit.ts      # CopilotKit Runtime (GraphQL <-> AG-UI)
+-- scripts/
|   +-- deploy_all.py                 # AWS deployment orchestrator
|   +-- utils.py                      # AWS helpers
+-- docs/
    +-- architecture-local.md         # Local development architecture
    +-- architecture-agentcore.md     # AgentCore deployment architecture
```

## Prerequisites

- **AWS CLI** configured with credentials (Cognito + Bedrock access)
- **Python 3.12+**
- **Node.js 18+** with npm

## Local Development

Local mode runs 4 components on your machine. Only Cognito (for OAuth) and Bedrock (for LLM) require AWS access. Data is stored in-memory (no DynamoDB needed).

```
Frontend :3001 --> CopilotKit Runtime :4000 --> AG-UI Agent :8081 --> MCP Server :8000
  (React)           (GraphQL<->AG-UI)         (Strands+MCP Client)    (FastMCP)
```

### 1. Create Python venv and install dependencies

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r agent/requirements.txt -r mcp_server/requirements.txt pyyaml
```

### 2. Install frontend dependencies

```bash
cd frontend && npm install && cd ..
```

### 3. Deploy Cognito (one-time setup)

```bash
./run_local.sh setup
```

### 4. Start all components

```bash
./run_local.sh
```

| Component | Port | Description |
|-----------|------|-------------|
| MCP Server | 8000 | FastMCP with elicitation + sampling tools |
| AG-UI Agent | 8081 | Strands agent with MCP client + handlers |
| CopilotKit Runtime | 4000 | Node.js bridge: GraphQL <-> AG-UI SSE |
| Frontend | 3001 | React + CopilotKit chat UI |

Open **http://localhost:3001** in your browser.

## Demo Walkthrough

1. **"Add $50 for groceries"** - Direct MCP tool call, renders expense card
2. **"Add an expense interactively"** - Agent collects details via chat, then triggers MCP Elicitation flow
3. **"Analyze my spending"** - MCP Sampling: server delegates LLM analysis to client
4. **"Show my balance"** - Direct MCP tool call with persistent balance

## Deploy to AgentCore Runtime

See [docs/architecture-agentcore.md](docs/architecture-agentcore.md) for the full deployed architecture.

### Deploy

```bash
./deploy.sh
```

This performs 4 steps:
1. **CloudFormation** - Cognito user pool, DynamoDB table, IAM roles
2. **MCP Server** - Container deploy to AgentCore Runtime via CodeBuild (~1 min)
3. **AG-UI Agent** - Container deploy to AgentCore Runtime via CodeBuild (~1 min)
4. **Frontend config** - Writes `frontend/.env` with agent URL and bearer token

### Test the deployed solution

```bash
cd frontend

# Get a fresh Cognito token (tokens expire after 1 hour)
AGENT_URL=$(grep VITE_AGENT_URL .env | cut -d= -f2-) \
BEARER_TOKEN=$(aws cognito-idp initiate-auth \
  --client-id $(grep VITE_WEB_CLIENT_ID .env | cut -d= -f2-) \
  --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=testuser@example.com,PASSWORD=DemoPass123! \
  --region us-east-1 --query AuthenticationResult.AccessToken --output text) \
npx tsx src/server/copilotkit.ts &

# Start frontend
npx vite --port 3001
# Open http://localhost:3001
# First request may take 15-20s for AgentCore cold start
```

### Incremental deployment

```bash
./deploy.sh --skip-infra                # Skip CloudFormation
./deploy.sh --skip-infra --skip-server  # Only redeploy agent
```

### Teardown

```bash
./deploy.sh --teardown
```

Removes all AWS resources (runtimes, CloudFormation stack) and auto-generated local files.

## Configuration

Edit `config.yaml`:

| Key | Description | Default |
|-----|-------------|---------|
| `project.name` | Resource name prefix | `agui-mcp-demo` |
| `project.region` | AWS region | `us-east-1` |
| `model.model_id` | Bedrock model for agent + sampling | Claude Sonnet |
| `mcp_server.agent_name` | MCP server runtime name (letters/numbers/underscores only) | `agui_mcp_fin_server` |
| `agent.agent_name` | AG-UI agent runtime name (letters/numbers/underscores only) | `agui_mcp_fin_agent` |

## Known Limitations

- **Cognito token expiry**: Bearer tokens expire after 1 hour. Refresh by re-running the `initiate-auth` command before starting the CopilotKit Runtime.
- **Cold starts**: First request to a deployed agent takes 15-20s for container cold start.
- **Agent names**: Must use only letters, numbers, and underscores (no hyphens). This is an AgentCore Runtime constraint.
