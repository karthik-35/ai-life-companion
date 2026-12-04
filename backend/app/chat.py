"""Owner-scoped chat API. Database work stays off the async provider event loop."""

import asyncio
import hashlib
import json
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import DB, CSRFIdentity, CurrentUser, utcnow
from app.errors import APIError
from app.items import owned_query
from app.models import AuthRateLimit, ChatTurn, Conversation, Message, User
from app.providers import ProviderError, provider_models
from app.security import token_hash

router = APIRouter(prefix="/conversations", tags=["chat"])


def validate_title(value: str) -> str:
    value.encode("utf-8")
    if "\x00" in value:
        raise ValueError("Title must contain valid text")
    return value


class ConversationBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(default="New conversation", min_length=1, max_length=120)
    provider: str | None = Field(default=None, max_length=20)
    model: str | None = Field(default=None, max_length=100)

    _title = field_validator("title")(validate_title)


class RenameBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)

    _title = field_validator("title")(validate_title)


class ConversationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    provider: str
    model: str
    created_at: datetime
    updated_at: datetime


class MessageBody(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    request_id: UUID
    content: str = Field(min_length=1, max_length=8000)
    stream: bool = True

    @field_validator("content")
    @classmethod
    def valid_content(cls, value):
        value.encode("utf-8")
        if not value.strip() or "\x00" in value:
            raise ValueError("Message must contain text")
        return value


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    turn_id: UUID
    role: Literal["user", "assistant"]
    content: str
    provider: str
    model: str
    created_at: datetime


class TurnView(BaseModel):
    type: Literal["done"] = "done"
    request_id: UUID
    user_message: MessageView
    assistant_message: MessageView


class HistoryView(BaseModel):
    messages: list[MessageView]
    has_more: bool
    next_before: UUID | None


def find_conversation(db, user_id, conversation_id, lock=False):
    query = owned_query(Conversation, user_id).where(Conversation.id == conversation_id)
    conversation = db.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        raise APIError(404, "not_found", "Conversation not found")
    return conversation


def chat_rate(db, user_id, limit, operation="send"):
    now = utcnow()
    start = now.replace(second=0, microsecond=0)
    end = start + timedelta(minutes=1)
    key = token_hash(f"chat:{operation}:{user_id}:{start.isoformat()}")
    attempts = db.scalar(
        insert(AuthRateLimit)
        .values(bucket_key=key, window_start=start, expires_at=end, attempts=1)
        .on_conflict_do_update(
            index_elements=[AuthRateLimit.bucket_key],
            set_={"attempts": AuthRateLimit.attempts + 1},
        )
        .returning(AuthRateLimit.attempts)
    )
    db.commit()
    if attempts > limit:
        raise APIError(
            429,
            "rate_limited",
            "Too many messages. Try again shortly.",
            {"Retry-After": str(max(1, int((end - now).total_seconds())))},
        )


def history(db, conversation_id, limit, before=None):
    query = select(ChatTurn).where(
        ChatTurn.conversation_id == conversation_id, ChatTurn.status == "completed"
    )
    if before:
        cursor = db.scalar(
            select(ChatTurn).where(
                ChatTurn.id == before,
                ChatTurn.conversation_id == conversation_id,
                ChatTurn.status == "completed",
            )
        )
        if cursor is None:
            raise APIError(404, "not_found", "History cursor not found")
        from sqlalchemy import tuple_

        query = query.where(
            tuple_(ChatTurn.created_at, ChatTurn.id) < (cursor.created_at, cursor.id)
        )
    turns = db.scalars(
        query.order_by(ChatTurn.created_at.desc(), ChatTurn.id.desc()).limit(limit + 1)
    ).all()
    has_more = len(turns) > limit
    turns = turns[:limit]
    messages = db.scalars(select(Message).where(Message.turn_id.in_([t.id for t in turns]))).all()
    by_turn = {(m.turn_id, m.role): MessageView.model_validate(m) for m in messages}
    ordered = [by_turn[(t.id, role)] for t in reversed(turns) for role in ("user", "assistant")]
    return HistoryView(
        messages=ordered, has_more=has_more, next_before=turns[-1].id if has_more else None
    )


def result(db, turn):
    messages = {m.role: m for m in db.scalars(select(Message).where(Message.turn_id == turn.id))}
    return TurnView(
        request_id=turn.request_id,
        user_message=MessageView.model_validate(messages["user"]),
        assistant_message=MessageView.model_validate(messages["assistant"]),
    )


def claim(engine, settings, user_id, conversation_id, body):
    with Session(engine, expire_on_commit=False) as db:
        find_conversation(db, user_id, conversation_id)
        chat_rate(db, user_id, settings.chat_rate_limit)
        # Shared per-user lock serializes quotas and claims across workers.
        db.scalar(select(User).where(User.id == user_id).with_for_update())
        conversation = find_conversation(db, user_id, conversation_id, lock=True)
        turn = db.scalar(
            select(ChatTurn).where(
                ChatTurn.conversation_id == conversation_id, ChatTurn.request_id == body.request_id
            )
        )
        digest = hashlib.sha256(body.content.encode()).hexdigest()
        if turn and turn.input_hash != digest:
            raise APIError(
                409, "idempotency_conflict", "Use the original text when retrying this message."
            )
        if turn and turn.status == "completed":
            return {"replay": result(db, turn)}
        active = (
            select(ChatTurn)
            .join(Conversation)
            .where(
                Conversation.owner_id == user_id,
                ChatTurn.status == "pending",
                ChatTurn.lease_until > utcnow(),
            )
        )
        running = db.scalars(active).all()
        if any(t.conversation_id == conversation_id for t in running):
            raise APIError(
                409, "generation_active", "A reply is still being generated. Try again shortly."
            )
        if len(running) >= settings.chat_active_per_user:
            raise APIError(429, "busy", "Too many active replies. Wait for a reply to finish.")
        completed = db.scalar(
            select(func.count())
            .select_from(ChatTurn)
            .where(ChatTurn.conversation_id == conversation_id, ChatTurn.status == "completed")
        )
        attempts = db.scalar(
            select(func.count())
            .select_from(ChatTurn)
            .where(ChatTurn.conversation_id == conversation_id)
        )
        if completed * 2 + 2 > settings.chat_max_messages or (
            turn is None and attempts >= settings.chat_max_messages * 2
        ):
            raise APIError(
                409, "conversation_limit", "This conversation is full. Start a new chat."
            )
        models = provider_models(settings)
        if conversation.model not in models.get(conversation.provider, []):
            raise APIError(
                503, "provider_unavailable", "This conversation's model is no longer enabled."
            )
        recent = history(db, conversation_id, settings.chat_context_messages // 2).messages
        # Keep complete pairs, newest first, within a conservative UTF-8 character budget.
        context = []
        used = len(body.content)
        pairs = [recent[i : i + 2] for i in range(0, len(recent), 2)]
        for pair in reversed(pairs):
            size = sum(len(m.content) for m in pair)
            if used + size > settings.chat_context_chars:
                break
            context[0:0] = [{"role": m.role, "content": m.content} for m in pair]
            used += size
        context.append({"role": "user", "content": body.content})
        attempt_id = uuid4()
        if turn is None:
            turn = ChatTurn(
                conversation_id=conversation_id, request_id=body.request_id, input_hash=digest
            )
            db.add(turn)
        turn.status = "pending"
        turn.attempt_id = attempt_id
        turn.lease_until = utcnow() + timedelta(seconds=settings.chat_timeout_seconds + 10)
        db.commit()
        return {
            "turn_id": turn.id,
            "attempt_id": attempt_id,
            "context": context,
            "provider": conversation.provider,
            "model": conversation.model,
        }


def fail_turn(engine, turn_id, attempt_id):
    with Session(engine) as db:
        db.execute(
            update(ChatTurn)
            .where(
                ChatTurn.id == turn_id,
                ChatTurn.attempt_id == attempt_id,
                ChatTurn.status == "pending",
            )
            .values(status="failed")
        )
        db.commit()


def complete_turn(engine, user_id, conversation_id, body, claimed, content):
    with Session(engine, expire_on_commit=False) as db:
        conversation = find_conversation(db, user_id, conversation_id, lock=True)
        turn = db.scalar(
            select(ChatTurn).where(ChatTurn.id == claimed["turn_id"]).with_for_update()
        )
        if (
            turn is None
            or turn.status != "pending"
            or turn.attempt_id != claimed["attempt_id"]
            or turn.lease_until <= utcnow()
        ):
            raise ProviderError("interrupted", "This reply was interrupted. Retry this message.")
        for role, text in [("user", body.content), ("assistant", content)]:
            db.add(
                Message(
                    turn_id=turn.id,
                    role=role,
                    content=text,
                    provider=conversation.provider,
                    model=conversation.model,
                )
            )
        turn.status = "completed"
        conversation.updated_at = utcnow()
        db.flush()
        value = result(db, turn)
        db.commit()
        return value


async def generate(request, user_id, conversation_id, body, claimed):
    engine = request.app.state.engine
    if "replay" in claimed:
        yield claimed["replay"].model_dump(mode="json")
        return
    completed = False
    try:
        async with asyncio.timeout(request.app.state.settings.chat_timeout_seconds):
            provider = request.app.state.provider_factory(
                request.app.state.settings, claimed["provider"]
            )
            chunks = []
            length = 0
            stream = provider.stream(claimed["context"], claimed["model"])
            try:
                async for delta in stream:
                    if await request.is_disconnected():
                        return
                    length += len(delta)
                    if length > request.app.state.settings.chat_output_max_chars:
                        raise ProviderError(
                            "output_limit",
                            "The AI response exceeded its limit. Try a shorter question.",
                        )
                    chunks.append(delta)
                    yield {"type": "delta", "text": delta}
            finally:
                await stream.aclose()
            content = "".join(chunks)
            if not content.strip():
                raise ProviderError(
                    "empty_response", "The AI provider returned no answer. Try again."
                )
            value = await asyncio.to_thread(
                complete_turn, engine, user_id, conversation_id, body, claimed, content
            )
            completed = True
            yield value.model_dump(mode="json")
    except (ProviderError, TimeoutError) as exc:
        error = (
            exc
            if isinstance(exc, ProviderError)
            else ProviderError("provider_timeout", "The AI provider timed out. Try again.")
        )
        yield {"type": "error", "code": error.code, "message": error.message}
    except Exception:
        # Stream headers have already been sent: use a sanitized in-band error.
        yield {
            "type": "error",
            "code": "chat_unavailable",
            "message": "Unable to save this reply. Retry this message.",
        }
    finally:
        if not completed:
            try:
                await asyncio.shield(
                    asyncio.to_thread(fail_turn, engine, claimed["turn_id"], claimed["attempt_id"])
                )
            except SQLAlchemyError:
                # The durable deadline permits recovery if PostgreSQL is unavailable.
                pass


@router.get("/providers")
def providers(request: Request, user: CurrentUser):
    config = request.app.state.settings
    return {
        "default_provider": config.chat_default_provider,
        "message_max_chars": config.chat_message_max_chars,
        "providers": [
            {
                "id": name,
                "models": models,
                "configured": name != "openai" or bool(config.openai_api_key.get_secret_value()),
            }
            for name, models in provider_models(config).items()
            if models
        ],
    }


@router.get("", response_model=list[ConversationView])
def list_conversations(
    db: DB,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000),
):
    return db.scalars(
        owned_query(Conversation, user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()


@router.post("", response_model=ConversationView, status_code=201)
def create_conversation(
    body: ConversationBody, request: Request, db: DB, user: CurrentUser, csrf: CSRFIdentity
):
    config = request.app.state.settings
    provider = body.provider or config.chat_default_provider
    models = provider_models(config).get(provider, [])
    model = body.model or (models[0] if models else "")
    if model not in models:
        raise APIError(422, "unsupported_model", "Choose an enabled provider and model.")
    chat_rate(db, user.id, 30, "create")
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    count = db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.owner_id == user.id)
    )
    if count >= config.chat_max_conversations:
        raise APIError(409, "conversation_limit", "Delete a conversation before starting another.")
    conversation = Conversation(owner_id=user.id, title=body.title, provider=provider, model=model)
    db.add(conversation)
    db.commit()
    return conversation


@router.get("/{conversation_id}", response_model=ConversationView)
def open_conversation(conversation_id: UUID, db: DB, user: CurrentUser):
    return find_conversation(db, user.id, conversation_id)


@router.get("/{conversation_id}/messages", response_model=HistoryView)
def get_messages(
    conversation_id: UUID,
    db: DB,
    user: CurrentUser,
    limit: int = Query(25, ge=1, le=50),
    before: UUID | None = None,
):
    find_conversation(db, user.id, conversation_id)
    return history(db, conversation_id, limit, before)


@router.patch("/{conversation_id}", response_model=ConversationView)
def rename_conversation(
    conversation_id: UUID, body: RenameBody, db: DB, user: CurrentUser, csrf: CSRFIdentity
):
    conversation = find_conversation(db, user.id, conversation_id, lock=True)
    conversation.title = body.title
    conversation.updated_at = utcnow()
    db.commit()
    return conversation


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, db: DB, user: CurrentUser, csrf: CSRFIdentity):
    db.delete(find_conversation(db, user.id, conversation_id, lock=True))
    db.commit()


@router.post(
    "/{conversation_id}/messages",
    response_model=TurnView,
    responses={
        200: {
            "description": "NDJSON events by default; JSON completed turn when stream=false",
            "content": {"application/x-ndjson": {"schema": {"type": "string"}}},
        }
    },
)
async def send_message(
    conversation_id: UUID,
    body: MessageBody,
    request: Request,
    db: DB,
    user: CurrentUser,
    csrf: CSRFIdentity,
):
    config = request.app.state.settings
    if len(body.content) > config.chat_message_max_chars:
        raise APIError(422, "message_too_long", "Your message is too long.")
    user_id = user.id
    db.close()  # Never hold a request dependency's pooled connection during generation.
    claimed = await asyncio.to_thread(
        claim, request.app.state.engine, config, user_id, conversation_id, body
    )
    events = generate(request, user_id, conversation_id, body, claimed)
    if not body.stream:
        try:
            async for event in events:
                if event["type"] == "done":
                    return event
                if event["type"] == "error":
                    raise APIError(503, event["code"], event["message"])
            raise APIError(503, "interrupted", "The reply was interrupted.")
        finally:
            await events.aclose()

    async def encoded():
        try:
            async for event in events:
                yield json.dumps(event, ensure_ascii=True) + "\n"
        finally:
            await events.aclose()

    return StreamingResponse(
        encoded(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )
