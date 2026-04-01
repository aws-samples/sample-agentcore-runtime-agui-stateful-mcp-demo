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
except ImportError:
    from agent.mcp_tools import create_mcp_client, get_gateway_token, GATEWAY_MCP_URL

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
    return future.result(timeout=60)


# ---------------------------------------------------------------------------
# Strands Tools that wrap MCP server calls via Gateway
# ---------------------------------------------------------------------------

@tool
def add_expense(user_alias: str, amount: float, description: str, category: str = "other") -> str:
    """Add a new expense. Calls the MCP server's add_expense tool via Gateway."""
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
    return _run_async(
        _call_mcp_tool("get_balance", {"user_alias": user_alias})
    )


@tool
def set_budget(user_alias: str, category: str, monthly_limit: float) -> str:
    """Set monthly budget for a category. Calls the MCP server via Gateway."""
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
    return _run_async(
        _call_mcp_tool("get_transactions", {"user_alias": user_alias})
    )


@tool
def interactive_add_expense(
    user_alias: str,
    amount: float,
    description: str,
    category: str,
) -> str:
    """
    Add an expense using the MCP server's interactive elicitation flow.
    The agent should first ask the user for amount, description, and category
    through the chat, then call this tool with the collected information.
    The MCP server will use elicitation to verify each step, and the agent's
    elicitation handler will provide the pre-collected answers.
    This demonstrates MCP Elicitation: server asks client for user input.
    """
    return _run_async(
        _call_mcp_tool_with_elicitation(
            "add_expense_interactive",
            {"user_alias": user_alias},
            amount=amount,
            description=description,
            category=category,
        )
    )


@tool
def analyze_spending(user_alias: str) -> str:
    """
    Get AI-powered spending analysis. Calls the MCP server's analyze_spending
    tool which uses MCP Sampling to delegate LLM inference to this agent.
    This demonstrates MCP Sampling: server asks client to perform LLM inference.
    """
    return _run_async(
        _call_mcp_tool_with_sampling("analyze_spending", {"user_alias": user_alias})
    )


# ---------------------------------------------------------------------------
# MCP Client helpers
# ---------------------------------------------------------------------------

async def _call_mcp_tool(tool_name: str, arguments: dict) -> str:
    """Call a direct MCP tool on the server via Gateway."""
    token = await get_gateway_token()
    async with create_mcp_client(GATEWAY_MCP_URL, token) as client:
        result = await client.call_tool(tool_name, arguments)
        return _extract_text(result)


async def _call_mcp_tool_with_elicitation(
    tool_name: str,
    arguments: dict,
    *,
    amount: float,
    description: str,
    category: str,
) -> str:
    """Call an MCP tool that uses elicitation, with pre-collected answers."""

    # Queue of responses to provide when the server elicits
    responses = iter([
        {"amount": amount},
        {"description": description},
        {"category": category},
        {"confirm": "Yes"},
    ])

    async def elicitation_handler(message, response_type, params, context):
        """
        Elicitation handler: called when the MCP server requests user input.
        Provides pre-collected answers from the AG-UI chat conversation.
        """
        logger.info(f"[Elicitation] Server asks: {message}")
        try:
            response = next(responses)
            logger.info(f"[Elicitation] Responding with: {response}")
            return response
        except StopIteration:
            logger.warning("[Elicitation] No more pre-collected responses")
            return {"confirm": "No"}

    token = await get_gateway_token()
    async with create_mcp_client(
        GATEWAY_MCP_URL, token, elicitation_handler=elicitation_handler
    ) as client:
        result = await client.call_tool(tool_name, arguments)
        return _extract_text(result)


async def _call_mcp_tool_with_sampling(tool_name: str, arguments: dict) -> str:
    """Call an MCP tool that uses sampling (delegates LLM to this agent)."""

    async def sampling_handler(messages, params, ctx):
        """
        Sampling handler: called when the MCP server requests LLM inference.
        Uses Bedrock to generate the response.
        Can return a plain string (fastmcp accepts str | CreateMessageResult).
        """
        logger.info("[Sampling] Server requests LLM inference")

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

        text = await asyncio.to_thread(_invoke_bedrock, prompt, max_tokens)
        logger.info(f"[Sampling] Generated {len(text)} chars from Bedrock")

        # Return plain string — fastmcp wraps it into CreateMessageResult
        return text

    token = await get_gateway_token()
    async with create_mcp_client(
        GATEWAY_MCP_URL, token, sampling_handler=sampling_handler
    ) as client:
        result = await client.call_tool(tool_name, arguments)
        return _extract_text(result)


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

You have access to a finance tracking system via MCP tools. Here's what you can do:

**Direct Operations:**
- Add expenses and income
- Check account balance
- Set monthly budgets per category
- View transaction history

**Interactive Features (MCP Elicitation):**
- When the user wants to add an expense interactively, first ask them for:
  1. The amount
  2. A description
  3. A category (food, transport, entertainment, bills, other)
- Then use the `interactive_add_expense` tool with the collected information.
- This triggers the MCP Elicitation flow where the server verifies each piece of data.

**AI Analysis (MCP Sampling):**
- When the user asks for spending analysis, use the `analyze_spending` tool.
- This triggers MCP Sampling where the server delegates AI analysis back to you.

**Guidelines:**
- Always use "demo_user" as the user_alias unless the user specifies otherwise.
- Format financial amounts with $ and 2 decimal places.
- Be helpful, concise, and proactive with financial advice.
- When adding expenses interactively, engage in a natural conversation to collect the details.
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=AGENT_PORT)
