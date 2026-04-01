#!/usr/bin/env python3
"""
One-click deployment script for the AG-UI + MCP Demo.

Deploys in order:
1. CloudFormation stack (Cognito, DynamoDB, IAM roles)
2. MCP Server to AgentCore Runtime (container deploy via CodeBuild)
3. AG-UI Agent to AgentCore Runtime (container deploy via CodeBuild)
4. Frontend configuration

Usage:
    python scripts/deploy_all.py [--config config.yaml] [--skip-infra] [--skip-server] [--skip-agent] [--teardown]
"""

import os
import sys
import json
import time
import argparse
import logging

import boto3

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from utils import (
    load_config,
    get_ssm_parameter,
    get_account_id,
    get_cognito_machine_client_secret,
    create_cognito_test_user,
    get_user_token,
    wait_for_stack,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def _cleanup_generated_dockerfile():
    """Remove auto-generated Dockerfile so each agent gets a fresh one."""
    for f in ["Dockerfile", ".dockerignore"]:
        path = os.path.join(PROJECT_ROOT, f)
        if os.path.exists(path):
            os.remove(path)
            logger.info(f"Cleaned up {f}")


# =========================================================================
# Step 1: Deploy Infrastructure (CloudFormation)
# =========================================================================

def deploy_infrastructure(config: dict) -> dict:
    project = config["project"]["name"]
    region = config["project"]["region"]
    stack_name = f"{project}-infrastructure"

    cf = boto3.client("cloudformation", region_name=region)

    template_path = os.path.join(PROJECT_ROOT, "infrastructure", "template.yaml")
    with open(template_path) as f:
        template_body = f.read()

    logger.info(f"Deploying CloudFormation stack: {stack_name}")

    try:
        cf.describe_stacks(StackName=stack_name)
        try:
            cf.update_stack(
                StackName=stack_name,
                TemplateBody=template_body,
                Parameters=[
                    {"ParameterKey": "ProjectName", "ParameterValue": project},
                    {"ParameterKey": "TestUserEmail", "ParameterValue": config["cognito"]["test_user_email"]},
                    {"ParameterKey": "TestUserPassword", "ParameterValue": config["cognito"]["test_user_password"]},
                ],
                Capabilities=["CAPABILITY_NAMED_IAM"],
            )
            wait_for_stack(stack_name, region)
        except cf.exceptions.ClientError as e:
            if "No updates are to be performed" in str(e):
                logger.info("Stack already up to date")
            else:
                raise
    except cf.exceptions.ClientError:
        cf.create_stack(
            StackName=stack_name,
            TemplateBody=template_body,
            Parameters=[
                {"ParameterKey": "ProjectName", "ParameterValue": project},
                {"ParameterKey": "TestUserEmail", "ParameterValue": config["cognito"]["test_user_email"]},
                {"ParameterKey": "TestUserPassword", "ParameterValue": config["cognito"]["test_user_password"]},
            ],
            Capabilities=["CAPABILITY_NAMED_IAM"],
        )
        wait_for_stack(stack_name, region)

    resp = cf.describe_stacks(StackName=stack_name)
    outputs = {}
    for o in resp["Stacks"][0].get("Outputs", []):
        outputs[o["OutputKey"]] = o["OutputValue"]

    logger.info(f"Infrastructure deployed. Outputs: {json.dumps(outputs, indent=2)}")

    create_cognito_test_user(
        outputs["UserPoolId"],
        config["cognito"]["test_user_email"],
        config["cognito"]["test_user_password"],
        region,
    )

    return outputs


# =========================================================================
# Step 2: Deploy MCP Server to AgentCore Runtime
# =========================================================================

def deploy_mcp_server(config: dict, infra_outputs: dict) -> str:
    from bedrock_agentcore_starter_toolkit import Runtime

    project = config["project"]["name"]
    region = config["project"]["region"]
    server_config = config["mcp_server"]

    _cleanup_generated_dockerfile()

    runtime = Runtime()
    runtime.configure(
        entrypoint=os.path.join(PROJECT_ROOT, "mcp_server", server_config["entrypoint"]),
        execution_role=infra_outputs["MCPServerRoleArn"],
        auto_create_ecr=True,
        requirements_file=os.path.join(
            PROJECT_ROOT, "mcp_server", server_config["requirements_file"]
        ),
        region=region,
        agent_name=server_config["agent_name"],
        authorizer_configuration={
            "customJWTAuthorizer": {
                "allowedClients": [infra_outputs["MachineClientId"]],
                "discoveryUrl": infra_outputs["DiscoveryUrl"],
            }
        },
        protocol="MCP",
        deployment_type="container",
        runtime_type="PYTHON_3_13",
    )

    server_env_vars = {
        "USE_DYNAMODB": "true",
        "DYNAMODB_TABLE_NAME": infra_outputs["DynamoDBTableName"],
        "AWS_REGION": region,
    }

    logger.info("Launching MCP Server to AgentCore Runtime...")
    result = runtime.launch(env_vars=server_env_vars)

    _cleanup_generated_dockerfile()

    agent_id = getattr(result, "agent_id", "") or ""
    logger.info(f"MCP Server deployed. Agent ID: {agent_id}")

    ssm = boto3.client("ssm", region_name=region)
    ssm.put_parameter(
        Name=f"/{project}/runtime/mcp-server-id",
        Value=agent_id,
        Type="String",
        Overwrite=True,
    )

    return agent_id


# =========================================================================
# Step 3: Deploy AG-UI Agent to AgentCore Runtime
# =========================================================================

def deploy_agui_agent(
    config: dict,
    infra_outputs: dict,
    mcp_server_id: str,
) -> str:
    from bedrock_agentcore_starter_toolkit import Runtime

    project = config["project"]["name"]
    region = config["project"]["region"]
    agent_config = config["agent"]
    account_id = get_account_id()

    machine_client_secret = get_cognito_machine_client_secret(
        infra_outputs["UserPoolId"],
        infra_outputs["MachineClientId"],
        region,
    )

    # Agent connects directly to MCP server runtime using Cognito JWT
    mcp_server_url = (
        f"https://bedrock-agentcore.{region}.amazonaws.com"
        f"/runtimes/{mcp_server_id}/invocations"
        f"?accountId={account_id}&qualifier=DEFAULT"
    )

    env_vars = {
        "AGENT_PORT": "8080",
        "AGENT_PATH": "/invocations",
        "AWS_REGION": region,
        "MODEL_ID": config["model"]["model_id"],
        "ACCOUNT_ID": account_id,
        "GATEWAY_MCP_URL": mcp_server_url,
        "COGNITO_TOKEN_URL": infra_outputs["TokenUrl"],
        "COGNITO_CLIENT_ID": infra_outputs["MachineClientId"],
        "COGNITO_CLIENT_SECRET": machine_client_secret,
        "COGNITO_SCOPE": f"{project}-api/invoke",
    }

    _cleanup_generated_dockerfile()

    runtime = Runtime()
    runtime.configure(
        entrypoint=os.path.join(PROJECT_ROOT, "agent", agent_config["entrypoint"]),
        execution_role=infra_outputs["AGUIAgentRoleArn"],
        auto_create_ecr=True,
        requirements_file=os.path.join(
            PROJECT_ROOT, "agent", agent_config["requirements_file"]
        ),
        region=region,
        agent_name=agent_config["agent_name"],
        authorizer_configuration={
            "customJWTAuthorizer": {
                "allowedClients": [
                    infra_outputs["MachineClientId"],
                    infra_outputs["WebClientId"],
                ],
                "discoveryUrl": infra_outputs["DiscoveryUrl"],
            }
        },
        protocol="AGUI",
        deployment_type="container",
        runtime_type="PYTHON_3_13",
    )

    logger.info("Launching AG-UI Agent to AgentCore Runtime...")
    result = runtime.launch(env_vars=env_vars)
    agent_id = getattr(result, "agent_id", "") or ""
    logger.info(f"AG-UI Agent deployed. Agent ID: {agent_id}")

    ssm = boto3.client("ssm", region_name=region)
    ssm.put_parameter(
        Name=f"/{project}/runtime/agui-agent-id",
        Value=agent_id,
        Type="String",
        Overwrite=True,
    )

    return agent_id


# =========================================================================
# Step 4: Configure Frontend
# =========================================================================

def configure_frontend(
    config: dict, infra_outputs: dict, agui_agent_id: str
):
    project = config["project"]["name"]
    region = config["project"]["region"]
    account_id = get_account_id()

    bearer_token = get_user_token(
        infra_outputs["UserPoolId"],
        infra_outputs["WebClientId"],
        config["cognito"]["test_user_email"],
        config["cognito"]["test_user_password"],
        region,
    )

    agent_url = (
        f"https://bedrock-agentcore.{region}.amazonaws.com"
        f"/runtimes/{agui_agent_id}/invocations"
        f"?accountId={account_id}&qualifier=DEFAULT"
    )

    env_content = f"""# Auto-generated by deploy_all.py
VITE_AGENT_URL={agent_url}
VITE_BEARER_TOKEN={bearer_token}
VITE_AWS_REGION={region}
VITE_AGENT_ID={agui_agent_id}
VITE_PROJECT_NAME={project}
VITE_WEB_CLIENT_ID={infra_outputs["WebClientId"]}
"""

    env_path = os.path.join(PROJECT_ROOT, "frontend", ".env")
    with open(env_path, "w") as f:
        f.write(env_content)

    logger.info(f"Frontend .env written to: {env_path}")
    logger.info(f"Agent URL: {agent_url}")


# =========================================================================
# Teardown
# =========================================================================

def teardown(config: dict):
    project = config["project"]["name"]
    region = config["project"]["region"]
    stack_name = f"{project}-infrastructure"

    logger.info("Starting teardown...")

    ssm = boto3.client("ssm", region_name=region)

    for key, label in [
        ("runtime/agui-agent-id", "AG-UI agent"),
        ("runtime/mcp-server-id", "MCP server"),
    ]:
        try:
            rid = ssm.get_parameter(Name=f"/{project}/{key}")["Parameter"]["Value"]
            client = boto3.client("bedrock-agentcore-control", region_name=region)
            client.delete_agent_runtime(agentRuntimeId=rid)
            logger.info(f"Deleted {label} runtime: {rid}")
        except Exception as e:
            logger.warning(f"Could not delete {label}: {e}")

    # Delete SSM parameters
    for suffix in ["runtime/mcp-server-id", "runtime/agui-agent-id"]:
        try:
            ssm.delete_parameter(Name=f"/{project}/{suffix}")
        except Exception:
            pass

    # Delete CloudFormation stack
    cf = boto3.client("cloudformation", region_name=region)
    try:
        cf.delete_stack(StackName=stack_name)
        logger.info(f"Deleting CloudFormation stack: {stack_name}")
        wait_for_stack(stack_name, region, timeout=600)
    except Exception as e:
        logger.warning(f"Stack deletion: {e}")

    logger.info("Teardown complete.")


# =========================================================================
# Main
# =========================================================================

def main():
    parser = argparse.ArgumentParser(description="Deploy AG-UI + MCP Demo")
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    parser.add_argument("--skip-infra", action="store_true")
    parser.add_argument("--skip-server", action="store_true")
    parser.add_argument("--skip-agent", action="store_true")
    parser.add_argument("--teardown", action="store_true", help="Remove all deployed resources")
    args = parser.parse_args()

    config = load_config(args.config)

    if args.teardown:
        teardown(config)
        return

    project = config["project"]["name"]
    region = config["project"]["region"]

    logger.info("=" * 60)
    logger.info("AG-UI + MCP Demo - One-Click Deployment")
    logger.info("=" * 60)
    logger.info(f"Project: {project}")
    logger.info(f"Region:  {region}")
    logger.info("")

    # Step 1: Infrastructure
    if args.skip_infra:
        logger.info("Skipping infrastructure deployment (--skip-infra)")
        cf = boto3.client("cloudformation", region_name=region)
        resp = cf.describe_stacks(StackName=f"{project}-infrastructure")
        infra_outputs = {}
        for o in resp["Stacks"][0].get("Outputs", []):
            infra_outputs[o["OutputKey"]] = o["OutputValue"]
    else:
        logger.info("Step 1/4: Deploying infrastructure...")
        infra_outputs = deploy_infrastructure(config)

    # Step 2: MCP Server
    if args.skip_server:
        logger.info("Skipping MCP server deployment (--skip-server)")
        mcp_server_id = get_ssm_parameter(
            f"/{project}/runtime/mcp-server-id", region
        )
    else:
        logger.info("Step 2/4: Deploying MCP Server...")
        mcp_server_id = deploy_mcp_server(config, infra_outputs)

    # Step 3: AG-UI Agent
    if args.skip_agent:
        logger.info("Skipping AG-UI agent deployment (--skip-agent)")
        agui_agent_id = get_ssm_parameter(
            f"/{project}/runtime/agui-agent-id", region
        )
    else:
        logger.info("Step 3/4: Deploying AG-UI Agent...")
        agui_agent_id = deploy_agui_agent(config, infra_outputs, mcp_server_id)

    # Step 4: Frontend config
    logger.info("Step 4/4: Configuring frontend...")
    configure_frontend(config, infra_outputs, agui_agent_id)

    logger.info("")
    logger.info("=" * 60)
    logger.info("DEPLOYMENT COMPLETE!")
    logger.info("=" * 60)
    logger.info(f"MCP Server ID:  {mcp_server_id}")
    logger.info(f"AG-UI Agent ID: {agui_agent_id}")


if __name__ == "__main__":
    main()
