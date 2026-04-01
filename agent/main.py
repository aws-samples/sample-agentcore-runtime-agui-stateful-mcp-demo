"""
AG-UI Agent with MCP Client capabilities.

This agent:
1. Serves as a CopilotKit-compatible AG-UI endpoint (Strands + ag_ui_strands)
2. Connects to the MCP Server via AgentCore Gateway as an MCP client
3. Provides elicitation_handler that bridges MCP elicitation to AG-UI frontend
4. Provides sampling_handler that calls Bedrock for MCP sampling requests
"""

import os
import asyncio
import json
import logging

import concurrent.futures

import boto3
from strands import Agent, tool
from strands.models.bedrock import BedrockModel
from ag_ui_strands import StrandsAgent, create_strands_app

try:
    from mcp_tools import create_mcp_client, get_gateway_token, GATEWAY_MCP_URL
    from events import emit_event, sse_event_stream, elicit_response_endpoint, wait_for_elicit_response
except ImportError:
    from agent.mcp_tools import create_mcp_client, get_gateway_token, GATEWAY_MCP_URL
    from agent.events import emit_event, sse_event_stream, elicit_response_endpoint, wait_for_elicit_response

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REGION = os.environ.get("AWS_REGION", "us-east-1")
MODEL_ID = os.environ.get("MODEL_ID", "us.anthropic.claude-sonnet-4-20250514-v1:0")
AGENT_PORT = int(os.environ.get("AGENT_PORT", "8080"))

# ---------------------------------------------------------------------------
# Bedrock client for sampling handler
# ---------------------------------------------------------------------------
bedrock_runtime = boto3.client("bedrock-runtime", region_name=REGION)


def _invoke_bedrock(prompt: str, max_tokens: int = 500) -> str:
    """Synchronous Bedrock invocation for the sampling handler."""
    response = bedrock_runtime.invoke_model(
        modelId=MODEL_ID,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }),
    )
    result = json.loads(response["body"].read())
    return result["content"][0]["text"]


# ---------------------------------------------------------------------------
# Helper: run async code from sync Strands tools (inside uvicorn's event loop)
# ---------------------------------------------------------------------------
_thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)


def _run_async(coro):
    """Run an async coroutine from a sync context by using a new event loop in a thread."""
    def _run():
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()
    future = _thread_pool.submit(_run)
    return future.result(timeout=300)  # 5 min — interactive elicitation can take a while


# ---------------------------------------------------------------------------
# Strands Tools that wrap MCP server calls via Gateway
# ---------------------------------------------------------------------------

@tool
def add_expense(user_alias: str, amount: float, description: str, category: str = "other") -> str:
    """Add a new expense. Calls the MCP server's add_expense tool via Gateway."""
    emit_event("tool_invoke", "agent", "agent", f"LLM invokes add_expense(${amount:.2f}, {description})", tool="add_expense")
    return _run_async(
        _call_mcp_tool("add_expense", {
            "user_alias": user_alias,
            "amount": amount,
            "description": description,
            "category": category,
        })
    )


@tool
def add_income(user_alias: str, amount: float, description: str, source: str = "salary") -> str:
    """Add income. Calls the MCP server's add_income tool via Gateway."""
    emit_event("tool_invoke", "agent", "agent", f"LLM invokes add_income(${amount:.2f}, {description})", tool="add_income")
    return _run_async(
        _call_mcp_tool("add_income", {
            "user_alias": user_alias,
            "amount": amount,
            "description": description,
            "source": source,
        })
    )


@tool
def get_balance(user_alias: str) -> str:
    """Get account balance. Calls the MCP server's get_balance tool via Gateway."""
    emit_event("tool_invoke", "agent", "agent", "LLM invokes get_balance()", tool="get_balance")
    return _run_async(
        _call_mcp_tool("get_balance", {"user_alias": user_alias})
    )


@tool
def set_budget(user_alias: str, category: str, monthly_limit: float) -> str:
    """Set monthly budget for a category. Calls the MCP server via Gateway."""
    emit_event("tool_invoke", "agent", "agent", f"LLM invokes set_budget({category}, ${monthly_limit:.2f})", tool="set_budget")
    return _run_async(
        _call_mcp_tool("set_budget", {
            "user_alias": user_alias,
            "category": category,
            "monthly_limit": monthly_limit,
        })
    )


@tool
def get_transactions(user_alias: str) -> str:
    """List all transactions. Calls the MCP server via Gateway."""
    emit_event("tool_invoke", "agent", "agent", "LLM invokes get_transactions()", tool="get_transactions")
    return _run_async(
        _call_mcp_tool("get_transactions", {"user_alias": user_alias})
    )


@tool
def interactive_add_expense(user_alias: str) -> str:
    """
    Add an expense interactively using MCP Elicitation.
    Call this tool immediately when the user wants to add an expense interactively.
    Do NOT ask the user for details first — the MCP server will collect each field
    step-by-step via the elicitation protocol, and the user will input them
    in the message flow panel on the left side of the screen.
    This demonstrates MCP Elicitation: server asks client for user input.
    """
    emit_event("tool_invoke", "agent", "agent", "LLM invokes interactive_add_expense()", tool="interactive_add_expense", feature="elicitation")
    return _run_async(
        _call_mcp_tool_with_elicitation(
            "add_expense_interactive",
            {"user_alias": user_alias},
        )
    )


@tool
def interactive_add_income(user_alias: str) -> str:
    """
    Add income interactively using MCP Elicitation.
    Call this tool immediately when the user wants to add income interactively.
    Do NOT ask the user for details first — the MCP server will collect each field
    step-by-step via the elicitation protocol, and the user will input them
    in the message flow panel on the left side of the screen.
    This demonstrates MCP Elicitation: server asks client for user input.
    """
    emit_event("tool_invoke", "agent", "agent", "LLM invokes interactive_add_income()", tool="interactive_add_income", feature="elicitation")
    return _run_async(
        _call_mcp_tool_with_elicitation(
            "add_income_interactive",
            {"user_alias": user_alias},
        )
    )


@tool
def analyze_spending(user_alias: str) -> str:
    """
    Get AI-powered spending analysis. Calls the MCP server's analyze_spending
    tool which uses MCP Sampling to delegate LLM inference to this agent.
    This demonstrates MCP Sampling: server asks client to perform LLM inference.
    """
    emit_event("tool_invoke", "agent", "agent", "LLM invokes analyze_spending()", tool="analyze_spending", feature="sampling")
    return _run_async(
        _call_mcp_tool_with_sampling("analyze_spending", {"user_alias": user_alias})
    )


# ---------------------------------------------------------------------------
# MCP Client helpers
# ---------------------------------------------------------------------------

async def _call_mcp_tool(tool_name: str, arguments: dict) -> str:
    """Call a direct MCP tool on the server via Gateway."""
    emit_event("call", "agent", "mcp_server", f"call_tool({tool_name})", tool=tool_name, data=arguments)
    token = await get_gateway_token()
    async with create_mcp_client(GATEWAY_MCP_URL, token) as client:
        result = await client.call_tool(tool_name, arguments)
        text = _extract_text(result)
        emit_event("result", "mcp_server", "agent", f"result: {text[:80]}", tool=tool_name)
        return text


async def _call_mcp_tool_with_elicitation(
    tool_name: str,
    arguments: dict,
) -> str:
    """
    Call an MCP tool that uses elicitation.
    Each elicitation request is forwarded to the frontend via SSE events.
    The user inputs their answer in the message flow panel, which POSTs to
    /elicit-response. The handler blocks until the user responds.
    """
    emit_event("call", "agent", "mcp_server", f"call_tool({tool_name})", tool=tool_name, data=arguments, feature="elicitation")

    step_index = [0]

    async def elicitation_handler(message, response_type, params, context):
        import uuid as _uuid
        import dataclasses as _dc
        request_id = str(_uuid.uuid4())[:8]
        step_index[0] += 1
        step_num = step_index[0]

        # Determine field name from response_type (dataclass generated by fastmcp)
        field_name = "value"
        if response_type:
            if _dc.is_dataclass(response_type):
                fields = [f.name for f in _dc.fields(response_type)]
                if fields:
                    field_name = fields[0]
            elif hasattr(response_type, "model_fields"):
                fields = list(response_type.model_fields.keys())
                if fields:
                    field_name = fields[0]

        logger.info(f"[Elicitation] Step {step_num}: Server asks: {message}")
        emit_event(
            "elicit_req", "mcp_server", "agent",
            f"elicit: {field_name}",
            tool=tool_name,
            data={"message": message, "request_id": request_id, "field": field_name, "step": step_num},
            feature="elicitation",
        )

        # Block until the frontend submits the user's response
        user_data = await asyncio.to_thread(wait_for_elicit_response, request_id, 120)

        if user_data is None:
            logger.warning(f"[Elicitation] Step {step_num}: Timed out waiting for user")
            emit_event("elicit_res", "agent", "mcp_server", "reply: timed out", tool=tool_name, feature="elicitation")
            return {"confirm": "No"}

        display_val = list(user_data.values())[0] if user_data else ""
        emit_event(
            "elicit_res", "agent", "mcp_server",
            f"reply: {field_name}={display_val}",
            tool=tool_name, data=user_data, feature="elicitation",
        )
        logger.info(f"[Elicitation] Step {step_num}: Responding with: {user_data}")
        return user_data

    token = await get_gateway_token()
    async with create_mcp_client(
        GATEWAY_MCP_URL, token, elicitation_handler=elicitation_handler
    ) as client:
        result = await client.call_tool(tool_name, arguments)
        text = _extract_text(result)
        emit_event("result", "mcp_server", "agent", f"result: {text[:80]}", tool=tool_name, feature="elicitation")
        return text


async def _call_mcp_tool_with_sampling(tool_name: str, arguments: dict) -> str:
    """Call an MCP tool that uses sampling (delegates LLM to this agent)."""

    emit_event("call", "agent", "mcp_server", f"call_tool({tool_name})", tool=tool_name, data=arguments, feature="sampling")

    async def sampling_handler(messages, params, ctx):
        """
        Sampling handler: called when the MCP server requests LLM inference.
        Uses Bedrock to generate the response.
        Can return a plain string (fastmcp accepts str | CreateMessageResult).
        """
        logger.info("[Sampling] Server requests LLM inference")
        emit_event("sample_req", "mcp_server", "agent", "sampling: LLM inference requested", tool=tool_name, feature="sampling")

        # Extract text from SamplingMessage objects
        parts = []
        if isinstance(messages, str):
            parts.append(messages)
        elif isinstance(messages, list):
            for m in messages:
                if isinstance(m, str):
                    parts.append(m)
                elif hasattr(m, "content"):
                    c = m.content
                    if hasattr(c, "text"):
                        parts.append(c.text)
                    else:
                        parts.append(str(c))
                else:
                    parts.append(str(m))
        prompt = " ".join(parts)

        max_tokens = 500
        if params and hasattr(params, "maxTokens") and params.maxTokens:
            max_tokens = params.maxTokens

        emit_event("sample_req", "agent", "bedrock", f"invoke model ({max_tokens} max tokens)", tool=tool_name, feature="sampling")
        text = await asyncio.to_thread(_invoke_bedrock, prompt, max_tokens)
        emit_event("sample_res", "bedrock", "agent", f"response ({len(text)} chars)", tool=tool_name, feature="sampling")
        logger.info(f"[Sampling] Generated {len(text)} chars from Bedrock")

        emit_event("sample_res", "agent", "mcp_server", "sampling: returning LLM result", tool=tool_name, feature="sampling")
        # Return plain string — fastmcp wraps it into CreateMessageResult
        return text

    token = await get_gateway_token()
    async with create_mcp_client(
        GATEWAY_MCP_URL, token, sampling_handler=sampling_handler
    ) as client:
        result = await client.call_tool(tool_name, arguments)
        text = _extract_text(result)
        emit_event("result", "mcp_server", "agent", f"result: {text[:80]}", tool=tool_name, feature="sampling")
        return text


def _extract_text(result) -> str:
    """Extract text content from MCP tool result."""
    if hasattr(result, "content"):
        parts = []
        for item in result.content:
            if hasattr(item, "text"):
                parts.append(item.text)
        return "\n".join(parts) if parts else str(result)
    return str(result)


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a Smart Finance Assistant that helps users manage their personal finances.

You have access to a finance tracking system via MCP tools.

**Tool Selection Guide — choose the right tool based on the user's intent:**
- "Add $50 for groceries" → use `add_expense` (direct expense, amount is negative)
- "Add $300 salary" or "Add income of $300" → use `add_income` (income, amount is positive)
- "Add an expense interactively" → use `interactive_add_expense` (MCP Elicitation demo)
- "Add income interactively" → use `interactive_add_income` (MCP Elicitation demo)
- "Show my balance" → use `get_balance`
- "Set a food budget of $500" → use `set_budget`
- "Analyze my spending" → use `analyze_spending` (MCP Sampling demo)
- "Show my transactions" → use `get_transactions`

**Important distinctions:**
- `add_expense` = spending money (negative amount). Use for purchases, bills, etc.
- `add_income` = earning money (positive amount). Use for salary, payments received, etc.
- `interactive_add_expense` = ONLY for expenses, collected interactively via MCP Elicitation.
- `interactive_add_income` = ONLY for income, collected interactively via MCP Elicitation.
  For both interactive tools: call IMMEDIATELY when the user asks. Do NOT ask for details
  first — the MCP server collects each field step-by-step via elicitation. The user inputs
  them in the message flow panel on the left.

**AI Analysis (MCP Sampling):**
- `analyze_spending` triggers MCP Sampling where the server delegates AI analysis back to you.

**Guidelines:**
- Always use "demo_user" as the user_alias unless the user specifies otherwise.
- Format financial amounts with $ and 2 decimal places.
- Be helpful, concise, and proactive with financial advice.
"""

# ---------------------------------------------------------------------------
# Create the Strands agent and AG-UI app
# ---------------------------------------------------------------------------

model = BedrockModel(
    model_id=MODEL_ID,
    region_name=REGION,
)

strands_agent = Agent(
    model=model,
    tools=[
        add_expense,
        add_income,
        get_balance,
        set_budget,
        get_transactions,
        interactive_add_expense,
        interactive_add_income,
        analyze_spending,
    ],
    system_prompt=SYSTEM_PROMPT,
)

agui_agent = StrandsAgent(
    agent=strands_agent,
    name="finance_assistant",
    description="Smart Finance Assistant with MCP Elicitation and Sampling",
)

# Create the FastAPI application — pure AG-UI protocol
# CopilotKit Runtime (Node.js) translates GraphQL <-> AG-UI SSE
AGENT_PATH = os.environ.get("AGENT_PATH", "/")
app = create_strands_app(agui_agent, path=AGENT_PATH, ping_path="/ping")

# SSE endpoint for real-time MCP interaction events (message flow panel)
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.get("/events")(sse_event_stream)
app.post("/elicit-response")(elicit_response_endpoint)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=AGENT_PORT)
