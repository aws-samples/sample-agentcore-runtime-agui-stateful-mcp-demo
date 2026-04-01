"""Shared AWS utility functions for deployment."""

import os
import json
import time
import boto3
import yaml
import logging

logger = logging.getLogger(__name__)


def load_config(config_path: str = None) -> dict:
    """Load project configuration from config.yaml."""
    if config_path is None:
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config.yaml",
        )
    with open(config_path) as f:
        return yaml.safe_load(f)


def get_ssm_parameter(name: str, region: str) -> str:
    """Get a parameter from SSM Parameter Store."""
    ssm = boto3.client("ssm", region_name=region)
    resp = ssm.get_parameter(Name=name)
    return resp["Parameter"]["Value"]


def get_ssm_parameters(prefix: str, region: str) -> dict:
    """Get all parameters under a prefix from SSM."""
    ssm = boto3.client("ssm", region_name=region)
    params = {}
    paginator = ssm.get_paginator("get_parameters_by_path")
    for page in paginator.paginate(Path=prefix, Recursive=True):
        for p in page["Parameters"]:
            key = p["Name"].split("/")[-1]
            params[key] = p["Value"]
    return params


def get_account_id() -> str:
    """Get the current AWS account ID."""
    return boto3.client("sts").get_caller_identity()["Account"]


def get_cognito_machine_client_secret(
    user_pool_id: str, client_id: str, region: str
) -> str:
    """Retrieve the Cognito machine client secret."""
    cognito = boto3.client("cognito-idp", region_name=region)
    resp = cognito.describe_user_pool_client(
        UserPoolId=user_pool_id, ClientId=client_id
    )
    return resp["UserPoolClient"].get("ClientSecret", "")


def create_cognito_test_user(
    user_pool_id: str, email: str, password: str, region: str
):
    """Create a test user in the Cognito user pool."""
    cognito = boto3.client("cognito-idp", region_name=region)
    try:
        cognito.admin_create_user(
            UserPoolId=user_pool_id,
            Username=email,
            UserAttributes=[{"Name": "email", "Value": email}],
            MessageAction="SUPPRESS",
        )
        cognito.admin_set_user_password(
            UserPoolId=user_pool_id,
            Username=email,
            Password=password,
            Permanent=True,
        )
        logger.info(f"Created test user: {email}")
    except cognito.exceptions.UsernameExistsException:
        logger.info(f"Test user already exists: {email}")


def get_user_token(
    user_pool_id: str,
    client_id: str,
    email: str,
    password: str,
    region: str,
) -> str:
    """Authenticate as the test user and return an access token."""
    cognito = boto3.client("cognito-idp", region_name=region)
    resp = cognito.initiate_auth(
        ClientId=client_id,
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": password},
    )
    return resp["AuthenticationResult"]["AccessToken"]


def wait_for_stack(stack_name: str, region: str, timeout: int = 600):
    """Wait for a CloudFormation stack to reach a terminal state."""
    cf = boto3.client("cloudformation", region_name=region)
    start = time.time()
    while time.time() - start < timeout:
        resp = cf.describe_stacks(StackName=stack_name)
        status = resp["Stacks"][0]["StackStatus"]
        if status.endswith("_COMPLETE"):
            logger.info(f"Stack {stack_name}: {status}")
            return status
        if status.endswith("_FAILED") or status == "ROLLBACK_COMPLETE":
            raise RuntimeError(f"Stack {stack_name} failed: {status}")
        logger.info(f"Stack {stack_name}: {status} - waiting...")
        time.sleep(10)
    raise TimeoutError(f"Stack {stack_name} did not complete in {timeout}s")
