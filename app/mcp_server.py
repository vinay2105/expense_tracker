
from datetime import date
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import JWTVerifier
from fastmcp.server.dependencies import get_access_token
from pydantic import Field
from typing_extensions import Annotated

from app.crud.expense import (
    create_expense,
    delete_expense,
    get_dashboard_statistics,
    get_recent_expenses,
    search_expenses,
)
from app.database import SessionLocal
from app.schemas.expense import (
    ExpenseCreate,
    ExpenseResponse,
    ExpenseSummaryResponse,
)
from app.security import ALGORITHM, SECRET_KEY


mcp = FastMCP(
    name="Spendly Expense MCP",
    instructions=(
        "Tools for the authenticated user's expenses. User identity must "
        "always come from the verified bearer token."
    ),
    auth=JWTVerifier(
        public_key=SECRET_KEY,
        algorithm=ALGORITHM,
    ),
)


def authenticated_user_id() -> int:
    token = get_access_token()

    if token is None:
        raise ToolError("Authentication required.")

    subject = token.claims.get("sub")

    try:
        return int(subject)
    except (TypeError, ValueError):
        raise ToolError("Invalid authenticated user identity.")


def expense_data(expense) -> dict:
    return ExpenseResponse.model_validate(expense).model_dump(mode="json")


@mcp.tool(
    name="get_my_expense_summary",
    description="Get the authenticated user's current month spending summary.",
)
def get_my_expense_summary() -> dict:
    user_id = authenticated_user_id()

    with SessionLocal() as db:
        summary = get_dashboard_statistics(db, user_id)
        return ExpenseSummaryResponse.model_validate(summary).model_dump(mode="json")


@mcp.tool(
    name="list_my_recent_expenses",
    description="List the authenticated user's most recent expenses.",
)
def list_my_recent_expenses(
    limit: Annotated[int, Field(ge=1, le=100)] = 10,
) -> list[dict]:
    user_id = authenticated_user_id()

    with SessionLocal() as db:
        expenses = get_recent_expenses(db, user_id, limit)
        return [expense_data(expense) for expense in expenses]


@mcp.tool(
    name="search_my_expenses",
    description="Search the authenticated user's expenses using optional filters.",
)
def search_my_expenses(
    category: Annotated[str | None, Field(max_length=50)] = None,
    start_date: date | None = None,
    end_date: date | None = None,
    description: Annotated[str | None, Field(max_length=255)] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
) -> list[dict]:
    if start_date and end_date and start_date > end_date:
        raise ToolError("start_date must be on or before end_date.")

    user_id = authenticated_user_id()

    with SessionLocal() as db:
        expenses = search_expenses(
            db,
            user_id,
            category=category,
            start_date=start_date,
            end_date=end_date,
            description=description,
            limit=limit,
        )

        return [expense_data(expense) for expense in expenses]


@mcp.tool(
    name="get_my_category_breakdown",
    description="Get the authenticated user's current month category breakdown.",
)
def get_my_category_breakdown() -> list[dict]:
    user_id = authenticated_user_id()

    with SessionLocal() as db:
        summary = get_dashboard_statistics(db, user_id)

        return [
            {
                **category,
                "total": str(category["total"]),
            }
            for category in summary["categories"]
        ]


@mcp.tool(
    name="add_my_expense",
    description="Add an expense for the authenticated user.",
)
def add_my_expense(
    amount: Annotated[float, Field(gt=0)],
    category: Annotated[str, Field(min_length=1, max_length=50)],
    description: Annotated[str, Field(min_length=1, max_length=255)],
    payment_method: Annotated[str, Field(min_length=1, max_length=50)] = "Other",
    expense_date: date | None = None,
) -> dict:
    user_id = authenticated_user_id()

    if expense_date is None:
        expense_date = date.today()

    expense = ExpenseCreate(
        amount=amount,
        category=category,
        description=description,
        payment_method=payment_method,
        expense_date=expense_date,
    )

    with SessionLocal() as db:
        created_expense = create_expense(db, user_id, expense)
        return expense_data(created_expense)


@mcp.tool(
    name="delete_my_expense",
    description=(
        "Delete an expense owned by the authenticated user. "
        "Require explicit user confirmation before calling."
    ),
)
def delete_my_expense(
    expense_id: Annotated[int, Field(gt=0)],
) -> dict:
    user_id = authenticated_user_id()

    with SessionLocal() as db:
        deleted = delete_expense(db, user_id, expense_id)

        if not deleted:
            raise ToolError("Expense not found.")

    return {
        "deleted": True,
        "expense_id": expense_id,
    }


mcp_http_app = mcp.http_app(
    path="/",
    stateless_http=True,
)
