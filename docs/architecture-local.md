# Local Development Architecture

## Component Diagram

```
 Browser (localhost:3001)
 +----------------------------------------------+
 |  React + CopilotKit Frontend                 |
 |  - Chat sidebar (CopilotSidebar)             |
 |  - Tool card rendering (useCopilotAction)    |
 |  - Sends GraphQL to CopilotKit Runtime       |
 +---------------------+------------------------+
                        | GraphQL (POST)
                        v
 CopilotKit Runtime (localhost:4000)
 +----------------------------------------------+
 |  Node.js / @copilotkit/runtime               |
 |  - Translates GraphQL <-> AG-UI SSE          |
 |  - Uses HttpAgent from @ag-ui/client         |
 |  - Agent registered as "default"             |
 +---------------------+------------------------+
                        | AG-UI Protocol (SSE over HTTP POST)
                        v
 AG-UI Agent (localhost:8081)
 +----------------------------------------------+
 |  Python / Strands + ag_ui_strands            |
 |  - StrandsAgent wraps Strands Agent          |
 |  - create_strands_app() serves FastAPI       |
 |  - Bedrock Claude for LLM (via boto3)        |
 |  - Strands @tool functions wrap MCP calls    |
 |  - elicitation_handler (pre-collected input) |
 |  - sampling_handler (calls Bedrock)          |
 +---------------------+------------------------+
                        | MCP Client (StreamableHttpTransport)
                        | Direct connection (no Gateway)
                        v
 MCP Server (localhost:8000)
 +----------------------------------------------+
 |  Python / FastMCP                            |
 |  - add_expense, add_income, get_balance, ... |
 |  - add_expense_interactive (Elicitation)     |
 |  - analyze_spending (Sampling)               |
 |  - In-memory FinanceDB (no DynamoDB needed)  |
 +----------------------------------------------+


 AWS Cloud (only Cognito + Bedrock used locally)
 +----------------------------------------------+
 |  Cognito User Pool (OAuth2 JWT)              |
 |  - Machine client (agent auth)               |
 |  - Web client (frontend auth)                |
 |  - Test user for token generation            |
 +----------------------------------------------+
 |  Amazon Bedrock                              |
 |  - Claude Sonnet model invocation            |
 |  - Used by AG-UI agent + sampling handler    |
 +----------------------------------------------+
```

## Data Flow: Interactive Expense (MCP Elicitation)

```
User                  Frontend          Runtime         AG-UI Agent           MCP Server
 |                       |                 |                 |                     |
 |-- "Add expense" ----->|                 |                 |                     |
 |                       |-- GraphQL ----->|                 |                     |
 |                       |                 |-- AG-UI SSE -->|                     |
 |                       |                 |                 |-- Strands LLM ----->| (Bedrock)
 |                       |<-- stream text -|<-- SSE ---------|                     |
 |<-- "What amount?" ----|                 |                 |                     |
 |                       |                 |                 |                     |
 |-- "$25.50 food" ----->|                 |                 |                     |
 |                       |-- GraphQL ----->|                 |                     |
 |                       |                 |-- AG-UI SSE -->|                     |
 |                       |                 |                 |-- tool call -------->|
 |                       |                 |                 |   interactive_add   |
 |                       |                 |                 |                     |
 |                       |                 |                 |   <-- elicit(amount) |
 |                       |                 |                 |   --> {amount: 25.5} |
 |                       |                 |                 |   <-- elicit(desc)   |
 |                       |                 |                 |   --> {desc: "..."}  |
 |                       |                 |                 |   <-- elicit(cat)    |
 |                       |                 |                 |   --> {cat: "food"}  |
 |                       |                 |                 |   <-- elicit(confirm)|
 |                       |                 |                 |   --> {confirm: Yes} |
 |                       |                 |                 |                     |
 |                       |                 |                 |<-- "Added $25.50" --|
 |                       |<-- tool result -|<-- SSE ---------|                     |
 |<-- expense card ------|                 |                 |                     |
```

## Data Flow: Spending Analysis (MCP Sampling)

```
User                  Frontend          Runtime         AG-UI Agent           MCP Server
 |                       |                 |                 |                     |
 |-- "Analyze spending"->|                 |                 |                     |
 |                       |-- GraphQL ----->|                 |                     |
 |                       |                 |-- AG-UI SSE -->|                     |
 |                       |                 |                 |-- tool call -------->|
 |                       |                 |                 |   analyze_spending   |
 |                       |                 |                 |                     |
 |                       |                 |                 |     (fetch txns     |
 |                       |                 |                 |      from DB)       |
 |                       |                 |                 |                     |
 |                       |                 |                 |   <-- sample(prompt) |
 |                       |                 |                 |   --> Bedrock Claude |
 |                       |                 |                 |   <-- AI analysis    |
 |                       |                 |                 |   --> response       |
 |                       |                 |                 |                     |
 |                       |                 |                 |<-- analysis text ---|
 |                       |<-- stream text -|<-- SSE ---------|                     |
 |<-- analysis display --|                 |                 |                     |
```

## Ports

| Component | Port | Protocol |
|-----------|------|----------|
| MCP Server | 8000 | MCP (Streamable HTTP) |
| AG-UI Agent | 8081 | AG-UI (SSE over HTTP POST) |
| CopilotKit Runtime | 4000 | GraphQL |
| Frontend (Vite) | 3001 | HTTP |

## Authentication (Local)

Even in local mode, Cognito OAuth2 is used:
- **CloudFormation** deploys the Cognito User Pool with two clients
- **Machine client** (with secret): used by AG-UI agent to authenticate with MCP server
- **Web client** (no secret): used for frontend user token
- **Test user** created automatically with `admin-create-user`
- Tokens stored in `.env.local` by `run_local.sh setup`

## Key Differences from Deployed Mode

| Aspect | Local | Deployed (AgentCore) |
|--------|-------|---------------------|
| MCP Server | localhost:8000 | AgentCore Runtime (container) |
| AG-UI Agent | localhost:8081 | AgentCore Runtime (container) |
| Agent -> MCP | Direct HTTP (localhost) | Direct HTTPS (runtime-to-runtime) |
| DB backend | In-memory | DynamoDB |
| CopilotKit Runtime | localhost:4000 | localhost:4000 (alongside frontend) |
| Auth | Cognito (same) | Cognito (same) |
| Cold start | Instant | 15-20s first request |
