from fastapi import APIRouter

from app.api.v1.agent import router as agent_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.budgets import router as budgets_router
from app.api.v1.coverage import router as coverage_router
from app.api.v1.goals import router as goals_router
from app.api.v1.imports import router as imports_router
from app.api.v1.ledger import router as ledger_router
from app.api.v1.merchant_rules import router as merchant_rules_router

router = APIRouter()
router.include_router(ledger_router)
router.include_router(imports_router)
router.include_router(merchant_rules_router)
router.include_router(budgets_router)
router.include_router(coverage_router)
router.include_router(goals_router)
router.include_router(analytics_router)
router.include_router(agent_router)
