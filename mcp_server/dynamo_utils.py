"""
Finance DB - in-memory by default, DynamoDB when USE_DYNAMODB=true.
"""

import os
from datetime import datetime


class FinanceDB:
    """In-memory finance database. Swap to DynamoDB via USE_DYNAMODB=true."""

    def __init__(self, **kwargs):
        if os.environ.get("USE_DYNAMODB", "").lower() == "true":
            self._backend = _DynamoBackend(**kwargs)
        else:
            self._backend = _InMemoryBackend()

    def add_transaction(self, user_alias, txn_type, amount, description, category):
        return self._backend.add_transaction(user_alias, txn_type, amount, description, category)

    def set_budget(self, user_alias, category, monthly_limit):
        return self._backend.set_budget(user_alias, category, monthly_limit)

    def get_transactions(self, user_alias):
        return self._backend.get_transactions(user_alias)

    def get_budgets(self, user_alias):
        return self._backend.get_budgets(user_alias)

    def get_balance(self, user_alias):
        txns = self.get_transactions(user_alias)
        income = sum(float(t["amount"]) for t in txns if t["type"] == "income")
        expenses = sum(abs(float(t["amount"])) for t in txns if t["type"] == "expense")
        return {"balance": income - expenses, "income": income, "expenses": expenses}


class _InMemoryBackend:
    def __init__(self):
        self._data: dict[str, dict] = {}

    def _user(self, alias):
        if alias not in self._data:
            self._data[alias] = {"transactions": [], "budgets": []}
        return self._data[alias]

    def add_transaction(self, user_alias, txn_type, amount, description, category):
        ts = datetime.utcnow().isoformat()
        self._user(user_alias)["transactions"].append({
            "type": txn_type, "amount": amount,
            "description": description, "category": category, "timestamp": ts,
        })
        return f"Added {txn_type}: ${abs(amount):.2f} - {description} ({category})"

    def set_budget(self, user_alias, category, monthly_limit):
        budgets = self._user(user_alias)["budgets"]
        for b in budgets:
            if b["category"] == category:
                b["monthly_limit"] = monthly_limit
                return f"Budget set: {category} = ${monthly_limit:.2f}/month"
        budgets.append({"category": category, "monthly_limit": monthly_limit})
        return f"Budget set: {category} = ${monthly_limit:.2f}/month"

    def get_transactions(self, user_alias):
        return self._user(user_alias)["transactions"]

    def get_budgets(self, user_alias):
        return self._user(user_alias)["budgets"]


class _DynamoBackend:
    def __init__(self, region_name="us-east-1", table_name=None, **kwargs):
        import boto3
        from decimal import Decimal
        self._Decimal = Decimal
        table_name = table_name or os.environ.get("DYNAMODB_TABLE_NAME", "agui-mcp-demo-finance-tracker")
        self._table = boto3.resource("dynamodb", region_name=region_name).Table(table_name)

    def add_transaction(self, user_alias, txn_type, amount, description, category):
        ts = datetime.utcnow().isoformat()
        self._table.put_item(Item={
            "pk": f"USER#{user_alias}", "sk": f"TRANSACTION#{ts}",
            "type": txn_type, "amount": self._Decimal(str(amount)),
            "description": description, "category": category, "timestamp": ts,
        })
        return f"Added {txn_type}: ${abs(amount):.2f} - {description} ({category})"

    def set_budget(self, user_alias, category, monthly_limit):
        self._table.put_item(Item={
            "pk": f"USER#{user_alias}", "sk": f"BUDGET#{category}",
            "category": category, "monthly_limit": self._Decimal(str(monthly_limit)),
        })
        return f"Budget set: {category} = ${monthly_limit:.2f}/month"

    def get_transactions(self, user_alias):
        resp = self._table.query(
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues={":pk": f"USER#{user_alias}", ":prefix": "TRANSACTION#"},
        )
        return resp.get("Items", [])

    def get_budgets(self, user_alias):
        resp = self._table.query(
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues={":pk": f"USER#{user_alias}", ":prefix": "BUDGET#"},
        )
        return resp.get("Items", [])
