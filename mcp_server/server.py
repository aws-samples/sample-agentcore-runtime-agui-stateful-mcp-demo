"""
MCP Server with Elicitation and Sampling support.

Deployed to Bedrock AgentCore Runtime. Provides finance tracking tools:
- Direct tools: add_expense, add_income, get_balance, set_budget
- Elicitation tool: add_expense_interactive (multi-step user input)
- Sampling tool: analyze_spending (delegates LLM inference to client)
"""

import os
from pydantic import BaseModel
from fastmcp import FastMCP, Context
from fastmcp.server.elicitation import AcceptedElicitation
try:
    from dynamo_utils import FinanceDB
except ImportError:
    from mcp_server.dynamo_utils import FinanceDB


mcp = FastMCP(name="FinanceTracker-MCP-Server")

_region = (
    os.environ.get("AWS_REGION")
    or os.environ.get("AWS_DEFAULT_REGION")
    or "us-east-1"
)
db = FinanceDB(region_name=_region)


# ==================================================================
# Pydantic models for elicitation steps
# ==================================================================

class AmountInput(BaseModel):
    amount: float

class DescriptionInput(BaseModel):
    description: str

class CategoryInput(BaseModel):
    category: str

class SourceInput(BaseModel):
    source: str

class ConfirmInput(BaseModel):
    confirm: str


# ==================================================================
# Direct Tools
# ==================================================================

@mcp.tool()
def add_expense(user_alias: str, amount: float, description: str, category: str = "other") -> str:
    """Add a new expense transaction."""
    return db.add_transaction(user_alias, "expense", -abs(amount), description, category)


@mcp.tool()
def add_income(user_alias: str, amount: float, description: str, source: str = "salary") -> str:
    """Add a new income transaction."""
    return db.add_transaction(user_alias, "income", abs(amount), description, source)


@mcp.tool()
def get_balance(user_alias: str) -> str:
    """Get current account balance with income and expense totals."""
    data = db.get_balance(user_alias)
    return (
        f"Balance: ${data['balance']:.2f}\n"
        f"Total Income: ${data['income']:.2f}\n"
        f"Total Expenses: ${data['expenses']:.2f}"
    )


@mcp.tool()
def set_budget(user_alias: str, category: str, monthly_limit: float) -> str:
    """Set a monthly budget limit for a spending category."""
    return db.set_budget(user_alias, category, monthly_limit)


@mcp.tool()
def get_transactions(user_alias: str) -> str:
    """Get all transactions for a user."""
    transactions = db.get_transactions(user_alias)
    if not transactions:
        return "No transactions found."
    lines = []
    for t in transactions:
        amt = float(t["amount"])
        sign = "+" if amt > 0 else "-"
        lines.append(
            f"{sign}${abs(amt):.2f} | {t['description']} | {t['category']} | {t['timestamp'][:10]}"
        )
    return "\n".join(lines)


# ==================================================================
# Elicitation Tool - Interactive Expense Entry
# ==================================================================

@mcp.tool()
async def add_expense_interactive(user_alias: str, ctx: Context) -> str:
    """
    Interactively add a new expense using elicitation.
    Asks the user step-by-step for amount, description, category, and confirmation.
    This demonstrates MCP Elicitation where the server requests input from the client.
    """
    # Step 1: Ask for amount
    result = await ctx.elicit(
        message="Please enter the expense amount (e.g., 45.50):",
        response_type=AmountInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Expense entry cancelled at amount step."
    amount = result.data.amount

    # Step 2: Ask for description
    result = await ctx.elicit(
        message=f"Amount: ${amount:.2f}. Now enter a description for this expense:",
        response_type=DescriptionInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Expense entry cancelled at description step."
    description = result.data.description

    # Step 3: Ask for category
    result = await ctx.elicit(
        message=(
            f"Amount: ${amount:.2f}, Description: '{description}'. "
            "Choose a category (food, transport, entertainment, bills, other):"
        ),
        response_type=CategoryInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Expense entry cancelled at category step."
    category = result.data.category

    # Step 4: Confirm
    result = await ctx.elicit(
        message=(
            f"Please confirm adding this expense:\n"
            f"  Amount: ${amount:.2f}\n"
            f"  Description: {description}\n"
            f"  Category: {category}\n"
            f"Type 'Yes' to confirm or anything else to cancel:"
        ),
        response_type=ConfirmInput,
    )
    if not isinstance(result, AcceptedElicitation) or result.data.confirm.lower() != "yes":
        return "Expense entry cancelled by user."

    # Add the expense
    return db.add_transaction(user_alias, "expense", -abs(amount), description, category)


# ==================================================================
# Elicitation Tool - Interactive Income Entry
# ==================================================================

@mcp.tool()
async def add_income_interactive(user_alias: str, ctx: Context) -> str:
    """
    Interactively add new income using elicitation.
    Asks the user step-by-step for amount, description, source, and confirmation.
    This demonstrates MCP Elicitation where the server requests input from the client.
    """
    # Step 1: Ask for amount
    result = await ctx.elicit(
        message="Please enter the income amount (e.g., 3000.00):",
        response_type=AmountInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Income entry cancelled at amount step."
    amount = result.data.amount

    # Step 2: Ask for description
    result = await ctx.elicit(
        message=f"Amount: ${amount:.2f}. Now enter a description for this income:",
        response_type=DescriptionInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Income entry cancelled at description step."
    description = result.data.description

    # Step 3: Ask for source
    result = await ctx.elicit(
        message=(
            f"Amount: ${amount:.2f}, Description: '{description}'. "
            "Choose a source (salary, freelance, investment, gift, other):"
        ),
        response_type=SourceInput,
    )
    if not isinstance(result, AcceptedElicitation):
        return "Income entry cancelled at source step."
    source = result.data.source

    # Step 4: Confirm
    result = await ctx.elicit(
        message=(
            f"Please confirm adding this income:\n"
            f"  Amount: ${amount:.2f}\n"
            f"  Description: {description}\n"
            f"  Source: {source}\n"
            f"Type 'Yes' to confirm or anything else to cancel:"
        ),
        response_type=ConfirmInput,
    )
    if not isinstance(result, AcceptedElicitation) or result.data.confirm.lower() != "yes":
        return "Income entry cancelled by user."

    # Add the income
    return db.add_transaction(user_alias, "income", abs(amount), description, source)


# ==================================================================
# Sampling Tool - AI-Powered Spending Analysis
# ==================================================================

@mcp.tool()
async def analyze_spending(user_alias: str, ctx: Context) -> str:
    """
    Analyze spending patterns using the client's LLM via MCP Sampling.
    Fetches all transactions, then delegates AI analysis to the client.
    This demonstrates MCP Sampling where the server requests LLM inference from the client.
    """
    transactions = db.get_transactions(user_alias)

    if not transactions:
        return "No transactions found. Add some expenses first to get an analysis."

    # Build expense summary for the LLM
    expense_lines = []
    total = 0.0
    for t in transactions:
        if t["type"] == "expense":
            amt = abs(float(t["amount"]))
            total += amt
            expense_lines.append(f"- ${amt:.2f}: {t['description']} ({t['category']})")

    if not expense_lines:
        return "No expenses found to analyze."

    expenses_text = "\n".join(expense_lines)
    prompt = (
        f"Analyze the following expense data for user '{user_alias}':\n\n"
        f"{expenses_text}\n\n"
        f"Total expenses: ${total:.2f}\n\n"
        "Please provide:\n"
        "1. A brief spending summary by category\n"
        "2. The top spending areas\n"
        "3. Practical suggestions to reduce spending\n"
        "4. An overall financial health assessment\n"
        "Keep the analysis concise (under 200 words)."
    )

    # Delegate LLM inference to the client via MCP Sampling
    response = await ctx.sample(messages=prompt, max_tokens=500)

    return f"Spending Analysis for {user_alias}:\n\n{response.text}"


# ==================================================================
# Entry point
# ==================================================================

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8000, stateless_http=False)
