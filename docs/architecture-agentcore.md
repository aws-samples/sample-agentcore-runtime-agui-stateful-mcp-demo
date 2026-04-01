# AgentCore Runtime Deployment Architecture

## Solution Overview

This solution deploys a **Smart Finance Assistant** to Amazon Bedrock AgentCore Runtime,
demonstrating three key integration patterns:

1. **AG-UI Protocol** - CopilotKit frontend communicates with a Strands-based Python agent
   via the AG-UI streaming protocol (SSE over HTTP)
2. **MCP Elicitation** - The MCP server requests user input from the client step-by-step
   during tool execution (`ctx.elicit()`)
3. **MCP Sampling** - The MCP server delegates LLM inference to the client agent
   (`ctx.sample()`), which calls Amazon Bedrock

## High-Level Architecture

```
                              +------------------+
                              |     Browser      |
                              +--------+---------+
                                       |
                                  GraphQL POST
                                       |
                              +--------v---------+
                              | CopilotKit       |
                              | Runtime (Node.js)|
                              | localhost:4000   |
                              +--------+---------+
                                       |
                              AG-UI SSE + Bearer JWT
                                       |
+--------------------------------------v---------------------------------------+
|                    Amazon Bedrock AgentCore Runtime                           |
|                                                                              |
|  +--------------------------------------------------------------------+     |
|  |  AG-UI Agent (agui_mcp_fin_agent)                                  |     |
|  |  Python 3.13 | Strands + ag_ui_strands | Container Deploy          |     |
|  |                                                                    |     |
|  |  +------------------+  +-------------------+  +-----------------+  |     |
|  |  | Strands @tool    |  | elicitation_      |  | sampling_       |  |     |
|  |  | functions (x7)   |  | handler           |  | handler         |  |     |
|  |  | wrapping MCP     |  | (pre-collected    |  | (Bedrock Claude |  |     |
|  |  | client calls     |  |  user answers)    |  |  inference)     |  |     |
|  |  +--------+---------+  +-------------------+  +-----------------+  |     |
|  |           |                                                        |     |
|  +-----------|--------------------------------------------------------+     |
|              |                                                              |
|         MCP Client (HTTPS + Cognito JWT)                                    |
|         StreamableHttpTransport                                             |
|              |                                                              |
|  +-----------v--------------------------------------------------------+     |
|  |  MCP Server (agui_mcp_fin_server)                                  |     |
|  |  Python 3.13 | FastMCP | Container Deploy                         |     |
|  |                                                                    |     |
|  |  Tools:                                                            |     |
|  |  +-------------------+ +--------------------+ +------------------+ |     |
|  |  | Direct Tools      | | Elicitation Tool   | | Sampling Tool    | |     |
|  |  | - add_expense     | | add_expense_       | | analyze_spending | |     |
|  |  | - add_income      | |   interactive      | | ctx.sample() -> | |     |
|  |  | - get_balance     | | ctx.elicit() x4:   | |   client LLM    | |     |
|  |  | - set_budget      | |  1. amount         | |                  | |     |
|  |  | - get_transactions| |  2. description    | |                  | |     |
|  |  |                   | |  3. category       | |                  | |     |
|  |  |                   | |  4. confirm         | |                  | |     |
|  |  +-------------------+ +--------------------+ +------------------+ |     |
|  |           |                                                        |     |
|  +-----------+--------------------------------------------------------+     |
|              |                                                              |
+--------------------------------------+---------------------------------------+
                                       |
                          +------------+-------------+
                          |                          |
                 +--------v--------+        +--------v--------+
                 | Amazon DynamoDB |        | Amazon Bedrock  |
                 | finance-tracker |        | Claude Sonnet   |
                 | table           |        | (LLM inference) |
                 +-----------------+        +-----------------+

                 +-----------------------------------------------+
                 | Amazon Cognito User Pool                      |
                 | - Machine Client (agent -> MCP server auth)   |
                 | - Web Client (frontend -> agent auth)         |
                 +-----------------------------------------------+
```

## Component Details

### CopilotKit Runtime (Node.js)

**File**: `frontend/src/server/copilotkit.ts`

The CopilotKit React frontend speaks GraphQL. The CopilotKit Runtime is a lightweight
Node.js server that translates between CopilotKit's GraphQL protocol and the AG-UI SSE
protocol that the Python agent serves.

- Uses `@copilotkit/runtime` with `ExperimentalEmptyAdapter` (no built-in LLM - the agent has its own)
- Uses `HttpAgent` from `@ag-ui/client` to connect to the AG-UI agent
- Passes `Authorization: Bearer <JWT>` header for Cognito auth
- 120-second timeout configured for AgentCore cold starts
- Runs locally alongside the frontend (not deployed to AWS)

### AG-UI Agent

**Files**: `agent/main.py`, `agent/mcp_tools.py`

A Strands agent wrapped in the `ag_ui_strands.StrandsAgent` adapter, served via FastAPI.

**Key design decisions:**

| Decision | Reason |
|----------|--------|
| `concurrent.futures.ThreadPoolExecutor` for MCP calls | Strands `@tool` functions are synchronous, but MCP client calls are async. A new event loop runs in a separate thread to avoid conflict with uvicorn's event loop. |
| `AGENT_PATH=/invocations` env var | AgentCore routes all requests to `/invocations`. The FastAPI app reads this and registers the AG-UI endpoint at that path. |
| `try/except` imports (`from mcp_tools` vs `from agent.mcp_tools`) | CodeBuild runs `python -m agent.main` (package-style), local dev runs `python main.py` (direct). Both import styles must work. |
| Direct runtime-to-runtime MCP connection | Agent calls MCP server directly using Cognito JWT, not through AgentCore Gateway. |
| `BedrockModel` for LLM | Uses `us.anthropic.claude-sonnet-4-20250514-v1:0` via Strands' Bedrock integration. |

**Strands Tools (7 total):**

| Tool | MCP Feature | Description |
|------|-------------|-------------|
| `add_expense` | Direct tool | Adds expense via MCP `add_expense` |
| `add_income` | Direct tool | Adds income via MCP `add_income` |
| `get_balance` | Direct tool | Gets balance via MCP `get_balance` |
| `set_budget` | Direct tool | Sets budget via MCP `set_budget` |
| `get_transactions` | Direct tool | Lists transactions via MCP `get_transactions` |
| `interactive_add_expense` | **Elicitation** | Calls MCP `add_expense_interactive` with pre-collected user answers |
| `analyze_spending` | **Sampling** | Calls MCP `analyze_spending` which delegates LLM back to agent |

**MCP Client Authentication:**

The agent uses Cognito `client_credentials` OAuth2 flow to get a machine-to-machine JWT:
1. Reads `COGNITO_TOKEN_URL`, `COGNITO_CLIENT_ID`, `COGNITO_CLIENT_SECRET` from env
2. Posts to Cognito token endpoint with `grant_type=client_credentials`
3. Caches the access token (1-hour expiry)
4. Passes as `Authorization: Bearer <token>` to MCP server

### MCP Server

**Files**: `mcp_server/server.py`, `mcp_server/dynamo_utils.py`

A FastMCP server providing financial tracking tools with two advanced MCP features.

**MCP Elicitation (`add_expense_interactive`):**
```
Server                          Client (Agent)
  |                                |
  |-- ctx.elicit(AmountInput) ---->|  "Enter amount"
  |<-- {amount: 25.50} -----------|
  |                                |
  |-- ctx.elicit(DescriptionInput)>|  "Enter description"
  |<-- {description: "lunch"} ----|
  |                                |
  |-- ctx.elicit(CategoryInput) -->|  "Choose category"
  |<-- {category: "food"} --------|
  |                                |
  |-- ctx.elicit(ConfirmInput) --->|  "Confirm? Yes/No"
  |<-- {confirm: "Yes"} ----------|
  |                                |
  |-- db.add_transaction() ------->|  (DynamoDB write)
  |-- return "Added $25.50" ----->|
```

**MCP Sampling (`analyze_spending`):**
```
Server                          Client (Agent)
  |                                |
  |-- db.get_transactions() ------>|  (DynamoDB read)
  |-- build analysis prompt ------>|
  |-- ctx.sample(prompt) --------->|  "Analyze this data..."
  |                                |-- Bedrock Claude invoke
  |                                |<- AI analysis text
  |<-- SamplingResult.text --------|
  |-- return formatted analysis -->|
```

**Database Backend:**
- `USE_DYNAMODB=true` (deployed): DynamoDB with partition key `USER#{alias}` and sort keys `TRANSACTION#{timestamp}` / `BUDGET#{category}`
- `USE_DYNAMODB` unset (local): In-memory Python dict

### Frontend

**Files**: `frontend/src/App.tsx`, `frontend/src/server/copilotkit.ts`

React application using CopilotKit for the chat interface.

**Custom Tool Renderers:**

| Tool | Card Style | Rendering |
|------|-----------|-----------|
| `add_expense` | Blue left border | Amount, description, category badge |
| `interactive_add_expense` | Amber left border | Same + "Elicitation in Progress" badge |
| `analyze_spending` | Purple left border | "Sampling" status badge |
| `get_balance` | Green left border | Balance status |

### Infrastructure (CloudFormation)

**File**: `infrastructure/template.yaml`

| Resource | Type | Purpose |
|----------|------|---------|
| `CognitoUserPool` | User Pool | OAuth2 identity provider |
| `CognitoUserPoolDomain` | Domain | Token endpoint hosting |
| `CognitoResourceServer` | Resource Server | `agui-mcp-demo-api/invoke` scope |
| `CognitoMachineClient` | App Client | Agent-to-MCP server auth (with secret, client_credentials flow) |
| `CognitoWebClient` | App Client | Frontend-to-agent auth (no secret, USER_PASSWORD_AUTH) |
| `FinanceTrackerTable` | DynamoDB | Transaction and budget storage |
| `MCPServerRuntimeRole` | IAM Role | DynamoDB, ECR, CloudWatch access |
| `AGUIAgentRuntimeRole` | IAM Role | Bedrock invoke, ECR, CloudWatch, SSM access |
| SSM Parameters (x8) | SSM | Store resource IDs for deploy script |

## Deployment Pipeline

```
deploy.sh
  |
  +-- Clean stale files (Dockerfile, .bedrock_agentcore.yaml)
  |
  +-- Step 1: CloudFormation
  |     aws cloudformation deploy --template infrastructure/template.yaml
  |     ~1 min (Cognito, DynamoDB, IAM, SSM)
  |
  +-- Step 2: MCP Server (CodeBuild)
  |     bedrock_agentcore_starter_toolkit.Runtime()
  |       .configure(protocol="MCP", deployment_type="container")
  |       .launch(env_vars={USE_DYNAMODB: true, ...})
  |     ~1 min (CodeBuild ARM64 Docker build + ECR push + Runtime create)
  |     -> Clean Dockerfile (prevent reuse by agent)
  |
  +-- Step 3: AG-UI Agent (CodeBuild)
  |     Runtime()
  |       .configure(protocol="AGUI", deployment_type="container")
  |       .launch(env_vars={GATEWAY_MCP_URL: <mcp-server-url>, ...})
  |     ~1 min (CodeBuild ARM64 Docker build + ECR push + Runtime create)
  |
  +-- Step 4: Frontend Config
  |     Write frontend/.env (VITE_AGENT_URL, VITE_BEARER_TOKEN, VITE_WEB_CLIENT_ID)
  |
  +-- npm install (frontend dependencies)
  |
  +-- Print test instructions with inline client-id
```

### Why Container Deploy?

| Approach | Init Time | Result |
|----------|-----------|--------|
| `direct_code_deploy` | `pip install` at cold start | **Timeout** (>30s for strands-agents + deps) |
| `container` (CodeBuild) | Pre-built Docker image | **Works** (~5s container start) |

### Dockerfile Generation

The `bedrock_agentcore_starter_toolkit` auto-generates a Dockerfile at the project root
based on the configured entrypoint. Since both the MCP server and AG-UI agent share the
same project root, the Dockerfile must be **deleted between deploys** so each agent gets
the correct `CMD`:

- MCP Server: `CMD ["opentelemetry-instrument", "python", "-m", "mcp_server.server"]`
- AG-UI Agent: `CMD ["opentelemetry-instrument", "python", "-m", "agent.main"]`

## Authentication Architecture

```
+------------------+     USER_PASSWORD_AUTH     +------------------+
| Frontend User    |--------------------------->| Cognito          |
| (browser)        |<---- AccessToken (JWT) ----| Web Client       |
+------------------+                            | (no secret)      |
        |                                       +------------------+
        | Bearer JWT
        v
+------------------+     client_credentials     +------------------+
| AG-UI Agent      |--------------------------->| Cognito          |
| (AgentCore)      |<---- AccessToken (JWT) ----| Machine Client   |
+------------------+                            | (with secret)    |
        |
        | Bearer JWT
        v
+------------------+
| MCP Server       |
| (AgentCore)      |
| JWT Authorizer:  |
|  validates JWT   |
|  against Cognito |
|  discovery URL   |
+------------------+
```

**Token Lifecycle:**
- Cognito access tokens expire after **1 hour**
- The agent caches machine client tokens with expiry tracking
- The CopilotKit Runtime must be restarted with a fresh web client token after expiry
- `frontend/.env` contains `VITE_WEB_CLIENT_ID` for easy token refresh

## Teardown

```bash
./deploy.sh --teardown
```

1. **Stop local processes** - CopilotKit Runtime, Frontend, AG-UI Agent, MCP Server
2. **Delete AgentCore Runtimes** - AG-UI Agent, MCP Server (via SSM-stored IDs)
3. **Delete CloudFormation Stack** - Cognito, DynamoDB, IAM roles, SSM parameters
4. **Clean local files** - Dockerfile, .dockerignore, .bedrock_agentcore.yaml, .env.local, frontend/.env
