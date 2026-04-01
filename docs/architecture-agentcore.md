# AgentCore Runtime Deployment Architecture

## Component Diagram

```
 Browser
 +----------------------------------------------+
 |  React + CopilotKit Frontend                 |
 |  (localhost or S3 + CloudFront)              |
 +---------------------+------------------------+
                        | GraphQL (HTTP POST)
                        v
 CopilotKit Runtime (Node.js, localhost:4000)
 +----------------------------------------------+
 |  @copilotkit/runtime + @ag-ui/client         |
 |  Translates GraphQL <-> AG-UI SSE            |
 |  HttpAgent with Bearer token + 120s timeout  |
 +---------------------+------------------------+
                        | AG-UI SSE (HTTPS)
                        | Authorization: Bearer <Cognito JWT>
                        v
 Amazon Bedrock AgentCore Runtime
 +==============================================================================+
 |                                                                              |
 |  AG-UI Agent Runtime (container deploy via CodeBuild)                        |
 |  +------------------------------------------------------------------------+  |
 |  |  Python / Strands + ag_ui_strands                                      |  |
 |  |  - Serves AG-UI protocol on /invocations                               |  |
 |  |  - Bedrock Claude for LLM (via boto3)                                  |  |
 |  |  - MCP Client connects directly to MCP Server Runtime                  |  |
 |  |  - elicitation_handler (pre-collected user input)                      |  |
 |  |  - sampling_handler (calls Bedrock Claude)                             |  |
 |  +-----------------------------------+------------------------------------+  |
 |                                      |                                       |
 |                                      | MCP Client (HTTPS, Cognito JWT)       |
 |                                      | Direct runtime-to-runtime connection  |
 |                                      v                                       |
 |  MCP Server Runtime (container deploy via CodeBuild)                         |
 |  +------------------------------------------------------------------------+  |
 |  |  Python / FastMCP (stateless_http=False for elicitation/sampling)      |  |
 |  |  - Finance tools: add_expense, add_income, get_balance, set_budget     |  |
 |  |  - add_expense_interactive: Elicitation (ctx.elicit, 4-step flow)      |  |
 |  |  - analyze_spending: Sampling (ctx.sample -> client LLM)               |  |
 |  |  - DynamoDB backend (USE_DYNAMODB=true)                                |  |
 |  |  - JWT auth via Cognito (Machine Client)                               |  |
 |  +------------------------------------------------------------------------+  |
 |                                                                              |
 +==============================================================================+
                        |
          +-------------+---------------+
          |                             |
          v                             v
 +------------------+    +----------------------------+
 |  Amazon DynamoDB |    |  Amazon Bedrock            |
 |  finance-tracker |    |  Claude Sonnet model       |
 |  table           |    |  (Agent LLM + Sampling)    |
 +------------------+    +----------------------------+


 Amazon Cognito
 +----------------------------------------------+
 |  User Pool: agui-mcp-demo-user-pool          |
 |  - Machine Client (agent -> MCP server)      |
 |  - Web Client (frontend -> agent)            |
 |  - OAuth2 JWT tokens for all auth            |
 +----------------------------------------------+
```

## Deployment Steps (via deploy.sh)

```
Step 1: CloudFormation                Step 2: MCP Server (CodeBuild)
+---------------------------+         +---------------------------+
| - Cognito User Pool       |         | Container deploy to       |
| - DynamoDB Table          |  -----> | AgentCore Runtime         |
| - IAM Roles (x2)         |         | ENV: USE_DYNAMODB=true    |
| - SSM Parameters          |         | JWT auth (Machine Client) |
+---------------------------+         +---------------------------+
                                                  |
                                                  v
                                      Step 3: AG-UI Agent (CodeBuild)
                                      +---------------------------+
                                      | Container deploy to       |
                                      | AgentCore Runtime         |
                                      | ENV: GATEWAY_MCP_URL      |
                                      |   (direct to MCP server)  |
                                      | AGENT_PATH=/invocations   |
                                      +---------------------------+
                                                  |
                                                  v
                                      Step 4: Frontend Config
                                      +---------------------------+
                                      | Write frontend/.env:      |
                                      | - VITE_AGENT_URL          |
                                      | - VITE_BEARER_TOKEN       |
                                      | - VITE_WEB_CLIENT_ID      |
                                      +---------------------------+
```

## Key Deployment Details

### Container Deploy (not direct_code_deploy)
`strands-agents`, `ag-ui-strands`, and `fastmcp` have heavy transitive dependencies.
`direct_code_deploy` installs pip packages at cold start, which exceeds the 30-second
initialization timeout. Container deploy (via CodeBuild) pre-builds a Docker image with
all dependencies baked in.

### Agent Names
Must use only letters, numbers, and underscores (no hyphens). E.g., `agui_mcp_fin_agent`
not `agui-mcp-finance-agent`.

### Dockerfile Generation
The `bedrock_agentcore_starter_toolkit` generates a single Dockerfile at the project root.
When deploying multiple agents from the same project, the Dockerfile must be deleted between
deploys so each agent gets a fresh one with the correct entrypoint (CMD).

### Agent -> MCP Server Connection
The agent connects **directly** to the MCP Server Runtime using Cognito JWT auth.
Both runtimes are deployed to AgentCore with JWT authorizer configuration.

### AGENT_PATH
AgentCore routes incoming requests to `/invocations`. The AG-UI agent reads the `AGENT_PATH`
env var and registers its FastAPI endpoint at that path.

### Python Module Imports
CodeBuild runs `python -m agent.main` (package-style), while local dev runs `python main.py`.
The code uses try/except to handle both:
```python
try:
    from mcp_tools import create_mcp_client  # direct run
except ImportError:
    from agent.mcp_tools import create_mcp_client  # package run
```

## Authentication Flow

```
Frontend       CopilotKit Runtime    Cognito          AG-UI Agent         MCP Server
   |                  |                 |                  |                   |
   |--GraphQL-------->|                 |                  |                   |
   |                  |--AG-UI SSE----->|                  |                   |
   |                  | +Bearer JWT     |--validate JWT--->|                   |
   |                  |                 |                  |                   |
   |                  |                 |                  |--client_creds---->|
   |                  |                 |                  |  (Machine Client) |
   |                  |                 |                  |<--access_token----|
   |                  |                 |                  |                   |
   |                  |                 |                  |--MCP call-------->|
   |                  |                 |                  | +Bearer JWT       |
   |                  |                 |                  |<--MCP response----|
   |                  |                 |                  |                   |
   |<--stream---------|<--SSE-----------|                  |                   |
```

## IAM Roles

| Role | Trust Principal | Key Permissions |
|------|----------------|-----------------|
| MCP Server Role | `bedrock-agentcore.amazonaws.com` | DynamoDB (finance-tracker), ECR, CloudWatch |
| AG-UI Agent Role | `bedrock-agentcore.amazonaws.com` | Bedrock model invocation, ECR, CloudWatch, SSM, Secrets Manager |

## Testing the Deployed Solution

After `./deploy.sh` completes:

```bash
cd frontend

# Start CopilotKit Runtime with fresh token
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
# First request may take 15-20s (AgentCore cold start)
```

## Teardown

```bash
./deploy.sh --teardown
```

Removes:
1. AG-UI Agent Runtime
2. MCP Server Runtime
3. CloudFormation Stack (Cognito, DynamoDB, IAM)
4. SSM Parameters
5. Auto-generated local files (Dockerfile, .bedrock_agentcore.yaml, .env files)
