from fastapi import APIRouter

from app.api.v1.ledger import router as ledger_router

router = APIRouter()
router.include_router(ledger_router)
