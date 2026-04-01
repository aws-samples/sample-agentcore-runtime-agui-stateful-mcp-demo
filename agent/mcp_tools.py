"""
MCP Client utilities for connecting to the MCP Server via AgentCore Gateway.

Handles:
- Gateway URL construction
- OAuth2 token acquisition (Cognito client_credentials flow)
- MCP client session creation with optional elicitation/sampling handlers
"""

import os
import asyncio
import logging
from contextlib import asynccontextmanager

import requests
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------
REGION = os.environ.get("AWS_REGION", "us-east-1")
GATEWAY_ID = os.environ.get("GATEWAY_ID", "")
ACCOUNT_ID = os.environ.get("ACCOUNT_ID", "")

# Cognito OAuth2 settings for machine-to-machine auth
COGNITO_TOKEN_URL = os.environ.get("COGNITO_TOKEN_URL", "")
COGNITO_CLIENT_ID = os.environ.get("COGNITO_CLIENT_ID", "")
COGNITO_CLIENT_SECRET = os.environ.get("COGNITO_CLIENT_SECRET", "")
COGNITO_SCOPE = os.environ.get("COGNITO_SCOPE", "")

# Constructed Gateway MCP URL
GATEWAY_MCP_URL = os.environ.get(
    "GATEWAY_MCP_URL",
    f"https://bedrock-agentcore.{REGION}.amazonaws.com"
    f"/gateways/{GATEWAY_ID}/invocations"
    f"?accountId={ACCOUNT_ID}"
    if GATEWAY_ID and ACCOUNT_ID
    else "",
)

# Cache for OAuth tokens
_token_cache: dict = {"token": None, "expires_at": 0}


async def get_gateway_token() -> str:
    """
    Get an OAuth2 bearer token for Gateway authentication.
    Uses Cognito client_credentials flow.
    """
    import time

    # Return cached token if still valid
    if _token_cache["token"] and time.time() < _token_cache["expires_at"] - 60:
        return _token_cache["token"]

    if not COGNITO_TOKEN_URL or not COGNITO_CLIENT_ID:
        # Fallback: try to get token from environment
        token = os.environ.get("GATEWAY_BEARER_TOKEN", "")
        if token:
            return token
        raise ValueError(
            "No Cognito credentials or GATEWAY_BEARER_TOKEN configured. "
            "Set COGNITO_TOKEN_URL, COGNITO_CLIENT_ID, COGNITO_CLIENT_SECRET, "
            "and COGNITO_SCOPE environment variables."
        )

    def _fetch_token():
        resp = requests.post(
            COGNITO_TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": COGNITO_CLIENT_ID,
                "client_secret": COGNITO_CLIENT_SECRET,
                "scope": COGNITO_SCOPE,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        return resp.json()

    token_data = await asyncio.to_thread(_fetch_token)
    _token_cache["token"] = token_data["access_token"]
    _token_cache["expires_at"] = time.time() + token_data.get("expires_in", 3600)

    logger.info("Acquired new Gateway OAuth token")
    return _token_cache["token"]


@asynccontextmanager
async def create_mcp_client(
    url: str,
    bearer_token: str,
    elicitation_handler=None,
    sampling_handler=None,
):
    """
    Create an MCP client session connected to the Gateway.

    Args:
        url: The Gateway MCP endpoint URL
        bearer_token: OAuth2 bearer token for authentication
        elicitation_handler: Optional callback for MCP elicitation requests
        sampling_handler: Optional callback for MCP sampling requests

    Yields:
        A connected fastmcp.Client instance
    """
    transport = StreamableHttpTransport(
        url=url,
        headers={"Authorization": f"Bearer {bearer_token}"},
    )

    client_kwargs = {}
    if elicitation_handler:
        client_kwargs["elicitation_handler"] = elicitation_handler
    if sampling_handler:
        client_kwargs["sampling_handler"] = sampling_handler

    async with Client(transport, **client_kwargs) as client:
        yield client
