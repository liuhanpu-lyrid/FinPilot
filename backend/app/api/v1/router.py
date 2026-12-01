from fastapi import APIRouter

from app.api.v1.imports import router as imports_router
from app.api.v1.ledger import router as ledger_router
from app.api.v1.merchant_rules import router as merchant_rules_router

router = APIRouter()
router.include_router(ledger_router)
router.include_router(imports_router)
router.include_router(merchant_rules_router)
