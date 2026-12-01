from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import get_clock
from app.models.ledger import Category, User

DEFAULT_USER_ID = "default-user"
INCOME_CATEGORIES = ("Salary", "Allowance", "Other Income", "Uncategorized")
EXPENSE_CATEGORIES = (
    "Housing",
    "Groceries",
    "Dining",
    "Transportation",
    "Shopping",
    "Entertainment",
    "Utilities",
    "Healthcare",
    "Education",
    "Other Expenses",
    "Uncategorized",
)


def category_key(direction: str, name: str) -> str:
    slug = name.lower().replace(" ", "-")
    return f"cat-{direction}-{slug}"


def ensure_reference_data(session: Session) -> User:
    user = session.get(User, DEFAULT_USER_ID)
    if user is None:
        user = User(
            id=DEFAULT_USER_ID,
            display_name="Demo User",
            currency="HKD",
            timezone="Asia/Hong_Kong",
            created_at=get_clock().now_utc(),
        )
        session.add(user)
        session.flush()

    existing = set(
        session.execute(
            select(Category.direction, Category.name).where(Category.user_id == DEFAULT_USER_ID)
        ).all()
    )
    for direction, names in (("income", INCOME_CATEGORIES), ("expense", EXPENSE_CATEGORIES)):
        for name in names:
            if (direction, name) in existing:
                continue
            session.add(
                Category(
                    id=category_key(direction, name),
                    user_id=DEFAULT_USER_ID,
                    name=name,
                    direction=direction,
                    is_system=True,
                    is_active=True,
                )
            )
    session.flush()
    return user
