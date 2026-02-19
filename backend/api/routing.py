"""
Routing rules CRUD router — /routing
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.api.deps import require_auth
from backend.models.db import RoutingRule
from backend.models.session import get_db
from backend.schemas.api import RoutingRuleCreate, RoutingRuleOut

router = APIRouter(prefix="/routing", tags=["routing"], dependencies=[Depends(require_auth)])


@router.get("", response_model=list[RoutingRuleOut])
async def list_routing_rules(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(RoutingRule)
        .options(selectinload(RoutingRule.channel), selectinload(RoutingRule.account))
        .order_by(RoutingRule.created_at.desc())
    )
    rules = result.scalars().all()
    out: list[RoutingRuleOut] = []
    for r in rules:
        out.append(
            RoutingRuleOut(
                id=r.id,
                channel_id=r.channel_id,
                account_id=r.account_id,
                lot_multiplier_override=r.lot_multiplier_override,
                is_enabled=r.is_enabled,
                created_at=r.created_at,
                channel_name=r.channel.name if r.channel else None,
                account_label=r.account.label if r.account else None,
            )
        )
    return out


@router.post("", response_model=RoutingRuleOut, status_code=status.HTTP_201_CREATED)
async def create_routing_rule(body: RoutingRuleCreate, db: AsyncSession = Depends(get_db)):
    rule = RoutingRule(**body.model_dump())
    db.add(rule)
    await db.flush()
    await db.refresh(rule)
    return RoutingRuleOut(
        id=rule.id,
        channel_id=rule.channel_id,
        account_id=rule.account_id,
        lot_multiplier_override=rule.lot_multiplier_override,
        is_enabled=rule.is_enabled,
        created_at=rule.created_at,
    )


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_routing_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    rule = await db.get(RoutingRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Routing rule not found")
    await db.delete(rule)
