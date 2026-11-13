from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.auth import DB, CSRFIdentity, CurrentUser, csrf_identity
from app.errors import APIError
from app.models import UserOwned, WorkspaceItem

router = APIRouter(prefix="/items", tags=["private workspace items"])


def owned_query[Owned: UserOwned](model: type[Owned], user_id: UUID):
    """Always scope before filtering IDs; reuse this pattern for future owned resources."""
    return select(model).where(model.owner_id == user_id)


class ItemBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=120)


class ItemView(ItemBody):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime


def find_item(db, user_id: UUID, item_id: UUID) -> WorkspaceItem:
    item = db.scalar(owned_query(WorkspaceItem, user_id).where(WorkspaceItem.id == item_id))
    if item is None:
        raise APIError(404, "not_found", "Item not found")
    return item


@router.get("", response_model=list[ItemView])
def list_items(db: DB, user: CurrentUser, limit: int = Query(default=50, ge=1, le=100)):
    return db.scalars(
        owned_query(WorkspaceItem, user.id)
        .order_by(WorkspaceItem.created_at, WorkspaceItem.id)
        .limit(limit)
    ).all()


@router.post("", response_model=ItemView, status_code=201, dependencies=[Depends(csrf_identity)])
def create_item(body: ItemBody, db: DB, user: CurrentUser):
    item = WorkspaceItem(owner_id=user.id, label=body.label)
    db.add(item)
    db.commit()
    return item


@router.get("/{item_id}", response_model=ItemView)
def read_item(item_id: UUID, db: DB, user: CurrentUser):
    return find_item(db, user.id, item_id)


@router.patch("/{item_id}", response_model=ItemView)
def update_item(item_id: UUID, body: ItemBody, db: DB, user: CurrentUser, context: CSRFIdentity):
    item = find_item(db, user.id, item_id)
    item.label = body.label
    db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: UUID, db: DB, user: CurrentUser, context: CSRFIdentity):
    item = find_item(db, user.id, item_id)
    db.delete(item)
    db.commit()
