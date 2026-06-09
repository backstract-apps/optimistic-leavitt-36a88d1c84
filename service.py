from sqlalchemy.orm import Session, aliased
from database import SessionLocal
from sqlalchemy import and_, or_
from typing import *
from loguru import logger
from fastapi import Request, UploadFile, HTTPException, status
from fastapi.responses import RedirectResponse, StreamingResponse
import models, schemas
import boto3
import jwt
from datetime import datetime, timezone, date, time
import requests
import math
import os
import json
import random
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from agents import (
    Agent,
    Runner,
    RunConfig,
    ModelSettings,
    InputGuardrail,
    OutputGuardrail,
)
import agent_session_store as store


load_dotenv()


def convert_to_datetime(date_string):
    if isinstance(date_string, datetime):
        return date_string
    if date_string is None:
        return datetime.now()
    if not date_string.strip():
        return datetime.now()
    if "T" in date_string:
        try:
            return datetime.fromisoformat(date_string.replace("Z", "+00:00"))
        except ValueError:
            date_part = date_string.split("T")[0]
            try:
                return datetime.strptime(date_part, "%Y-%m-%d")
            except ValueError:
                return datetime.now()
    else:
        # Try to determine format based on first segment
        parts = date_string.split("-")
        if len(parts[0]) == 4:
            # Likely YYYY-MM-DD format
            try:
                return datetime.strptime(date_string, "%Y-%m-%d")
            except ValueError:
                return datetime.now()

        # Try DD-MM-YYYY format
        try:
            return datetime.strptime(date_string, "%d-%m-%Y")
        except ValueError:
            return datetime.now()

        # Fallback: try YYYY-MM-DD if not already tried
        if len(parts[0]) != 4:
            try:
                return datetime.strptime(date_string, "%Y-%m-%d")
            except ValueError:
                return datetime.now()

        return datetime.now()


class SessionStoreAdapter:

    def load_session(self, session_id: str) -> dict:
        return store.load_session_memory(session_id)

    def save_session(self, session_id: str, data: dict) -> None:
        store.save_session_memory(session_id, data)


_memory_adapter = SessionStoreAdapter()


async def agent_create_session(body: str):
    """Start a new chat session."""
    meta = store.create_session(title=body, session_id=body)
    return meta


async def agent_get_history(session_id: str):
    """Return the human-readable message history for a session."""
    if not store.get_session(session_id):
        raise HTTPException(404, "Session not found")
    messages = store.get_chat_history(session_id)
    return {"session_id": session_id, "messages": messages}


async def _agent_generate_title(
    first_message: str, run_config: RunConfig, agent: Agent
) -> str:
    """Ask the LLM for a short 4-word session title from the first user message."""
    try:
        result = await asyncio.wait_for(
            Runner.run(
                agent,
                f"Give a 4-word title (no quotes, no punctuation) that summarises this message: {first_message[:300]}",
                run_config=run_config,
            ),
            timeout=15,
        )
        title = str(result.final_output).strip()[:60]
        return title if title else first_message[:40]
    except Exception:
        return first_message[:40]


async def get_tags(
    request: Request,
    db: Session,
):

    query = db.query(models.Tags)

    tags_all = query.all()
    tags_all = [new_data.to_dict() for new_data in tags_all] if tags_all else tags_all

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tags_all": tags_all},
    }
    return res


async def get_tags_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Tags)
    query = query.filter(and_(models.Tags.id == id))

    tags_one = query.first()

    tags_one = (
        (tags_one.to_dict() if hasattr(tags_one, "to_dict") else vars(tags_one))
        if tags_one
        else tags_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tags_one": tags_one},
    }
    return res


async def post_tags(
    request: Request,
    db: Session,
    raw_data: schemas.PostTags,
):
    name: str = raw_data.name
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {"name": name, "created_at_dt": created_at_dt}
    new_tags = models.Tags(**record_to_be_added)
    db.add(new_tags)
    db.commit()
    db.refresh(new_tags)
    tags_inserted_record = new_tags.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tags_inserted_record": tags_inserted_record},
    }
    return res


async def put_tags_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutTagsId,
):
    id: str = raw_data.id
    name: str = raw_data.name
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.Tags)
    query = query.filter(and_(models.Tags.id == id))
    tags_edited_record = query.first()

    if tags_edited_record:
        for key, value in {
            "id": id,
            "name": name,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(tags_edited_record, key, value)

        db.commit()

        db.refresh(tags_edited_record)

        tags_edited_record = (
            tags_edited_record.to_dict()
            if hasattr(tags_edited_record, "to_dict")
            else vars(tags_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tags_edited_record": tags_edited_record},
    }
    return res


async def get_idea_tags(
    request: Request,
    db: Session,
):

    query = db.query(models.IdeaTags)

    idea_tags_all = query.all()
    idea_tags_all = (
        [new_data.to_dict() for new_data in idea_tags_all]
        if idea_tags_all
        else idea_tags_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"idea_tags_all": idea_tags_all},
    }
    return res


async def get_idea_tags_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.IdeaTags)
    query = query.filter(and_(models.IdeaTags.id == id))

    idea_tags_one = query.first()

    idea_tags_one = (
        (
            idea_tags_one.to_dict()
            if hasattr(idea_tags_one, "to_dict")
            else vars(idea_tags_one)
        )
        if idea_tags_one
        else idea_tags_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"idea_tags_one": idea_tags_one},
    }
    return res


async def post_idea_tags(
    request: Request,
    db: Session,
    raw_data: schemas.PostIdeaTags,
):
    idea_id: Union[int, float] = raw_data.idea_id
    tag_id: Union[int, float] = raw_data.tag_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "tag_id": tag_id,
        "idea_id": idea_id,
        "created_at_dt": created_at_dt,
    }
    new_idea_tags = models.IdeaTags(**record_to_be_added)
    db.add(new_idea_tags)
    db.commit()
    db.refresh(new_idea_tags)
    idea_tags_inserted_record = new_idea_tags.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"idea_tags_inserted_record": idea_tags_inserted_record},
    }
    return res


async def put_idea_tags_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutIdeaTagsId,
):
    id: str = raw_data.id
    idea_id: Union[int, float] = raw_data.idea_id
    tag_id: Union[int, float] = raw_data.tag_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.IdeaTags)
    query = query.filter(and_(models.IdeaTags.id == id))
    idea_tags_edited_record = query.first()

    if idea_tags_edited_record:
        for key, value in {
            "id": id,
            "tag_id": tag_id,
            "idea_id": idea_id,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(idea_tags_edited_record, key, value)

        db.commit()

        db.refresh(idea_tags_edited_record)

        idea_tags_edited_record = (
            idea_tags_edited_record.to_dict()
            if hasattr(idea_tags_edited_record, "to_dict")
            else vars(idea_tags_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"idea_tags_edited_record": idea_tags_edited_record},
    }
    return res


async def delete_idea_tags_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.IdeaTags)
    query = query.filter(and_(models.IdeaTags.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        idea_tags_deleted = record_to_delete.to_dict()
    else:
        idea_tags_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"idea_tags_deleted": idea_tags_deleted},
    }
    return res


async def delete_tags_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Tags)
    query = query.filter(and_(models.Tags.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        tags_deleted = record_to_delete.to_dict()
    else:
        tags_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"tags_deleted": tags_deleted},
    }
    return res


async def get_users(
    request: Request,
    db: Session,
):

    query = db.query(models.Users)

    users_all = query.all()
    users_all = (
        [new_data.to_dict() for new_data in users_all] if users_all else users_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_all": users_all},
    }
    return res


async def get_users_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))

    users_one = query.first()

    users_one = (
        (users_one.to_dict() if hasattr(users_one, "to_dict") else vars(users_one))
        if users_one
        else users_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_one": users_one},
    }
    return res


async def post_users(
    request: Request,
    db: Session,
    raw_data: schemas.PostUsers,
):
    email: str = raw_data.email
    password: str = raw_data.password
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "email": email,
        "password": password,
        "created_at_dt": created_at_dt,
    }
    new_users = models.Users(**record_to_be_added)
    db.add(new_users)
    db.commit()
    db.refresh(new_users)
    users_inserted_record = new_users.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_inserted_record": users_inserted_record},
    }
    return res


async def put_users_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUsersId,
):
    id: str = raw_data.id
    email: str = raw_data.email
    password: str = raw_data.password
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))
    users_edited_record = query.first()

    if users_edited_record:
        for key, value in {
            "id": id,
            "email": email,
            "password": password,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(users_edited_record, key, value)

        db.commit()

        db.refresh(users_edited_record)

        users_edited_record = (
            users_edited_record.to_dict()
            if hasattr(users_edited_record, "to_dict")
            else vars(users_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_edited_record": users_edited_record},
    }
    return res


async def get_comments(
    request: Request,
    db: Session,
):

    query = db.query(models.Comments)

    comments_all = query.all()
    comments_all = (
        [new_data.to_dict() for new_data in comments_all]
        if comments_all
        else comments_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"comments_all": comments_all},
    }
    return res


async def get_comments_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Comments)
    query = query.filter(and_(models.Comments.id == id))

    comments_one = query.first()

    comments_one = (
        (
            comments_one.to_dict()
            if hasattr(comments_one, "to_dict")
            else vars(comments_one)
        )
        if comments_one
        else comments_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"comments_one": comments_one},
    }
    return res


async def post_comments(
    request: Request,
    db: Session,
    raw_data: schemas.PostComments,
):
    idea_id: Union[int, float] = raw_data.idea_id
    author_id: Union[int, float] = raw_data.author_id
    body: str = raw_data.body
    parent_comment_id: Union[int, float] = raw_data.parent_comment_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "body": body,
        "idea_id": idea_id,
        "author_id": author_id,
        "created_at_dt": created_at_dt,
        "parent_comment_id": parent_comment_id,
    }
    new_comments = models.Comments(**record_to_be_added)
    db.add(new_comments)
    db.commit()
    db.refresh(new_comments)
    comments_inserted_record = new_comments.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"comments_inserted_record": comments_inserted_record},
    }
    return res


async def put_comments_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutCommentsId,
):
    id: str = raw_data.id
    idea_id: Union[int, float] = raw_data.idea_id
    author_id: Union[int, float] = raw_data.author_id
    body: str = raw_data.body
    parent_comment_id: Union[int, float] = raw_data.parent_comment_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.Comments)
    query = query.filter(and_(models.Comments.id == id))
    comments_edited_record = query.first()

    if comments_edited_record:
        for key, value in {
            "id": id,
            "body": body,
            "idea_id": idea_id,
            "author_id": author_id,
            "created_at_dt": created_at_dt,
            "parent_comment_id": parent_comment_id,
        }.items():
            setattr(comments_edited_record, key, value)

        db.commit()

        db.refresh(comments_edited_record)

        comments_edited_record = (
            comments_edited_record.to_dict()
            if hasattr(comments_edited_record, "to_dict")
            else vars(comments_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"comments_edited_record": comments_edited_record},
    }
    return res


async def delete_users_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        users_deleted = record_to_delete.to_dict()
    else:
        users_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"users_deleted": users_deleted},
    }
    return res


async def get_user_bookmarks(
    request: Request,
    db: Session,
):

    query = db.query(models.UserBookmarks)

    user_bookmarks_all = query.all()
    user_bookmarks_all = (
        [new_data.to_dict() for new_data in user_bookmarks_all]
        if user_bookmarks_all
        else user_bookmarks_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_bookmarks_all": user_bookmarks_all},
    }
    return res


async def get_user_bookmarks_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserBookmarks)
    query = query.filter(and_(models.UserBookmarks.id == id))

    user_bookmarks_one = query.first()

    user_bookmarks_one = (
        (
            user_bookmarks_one.to_dict()
            if hasattr(user_bookmarks_one, "to_dict")
            else vars(user_bookmarks_one)
        )
        if user_bookmarks_one
        else user_bookmarks_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_bookmarks_one": user_bookmarks_one},
    }
    return res


async def post_user_bookmarks(
    request: Request,
    db: Session,
    raw_data: schemas.PostUserBookmarks,
):
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "idea_id": idea_id,
        "user_id": user_id,
        "created_at_dt": created_at_dt,
    }
    new_user_bookmarks = models.UserBookmarks(**record_to_be_added)
    db.add(new_user_bookmarks)
    db.commit()
    db.refresh(new_user_bookmarks)
    user_bookmarks_inserted_record = new_user_bookmarks.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_bookmarks_inserted_record": user_bookmarks_inserted_record},
    }
    return res


async def put_user_bookmarks_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUserBookmarksId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.UserBookmarks)
    query = query.filter(and_(models.UserBookmarks.id == id))
    user_bookmarks_edited_record = query.first()

    if user_bookmarks_edited_record:
        for key, value in {
            "id": id,
            "idea_id": idea_id,
            "user_id": user_id,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(user_bookmarks_edited_record, key, value)

        db.commit()

        db.refresh(user_bookmarks_edited_record)

        user_bookmarks_edited_record = (
            user_bookmarks_edited_record.to_dict()
            if hasattr(user_bookmarks_edited_record, "to_dict")
            else vars(user_bookmarks_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_bookmarks_edited_record": user_bookmarks_edited_record},
    }
    return res


async def delete_comments_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Comments)
    query = query.filter(and_(models.Comments.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        comments_deleted = record_to_delete.to_dict()
    else:
        comments_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"comments_deleted": comments_deleted},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_callback(
    request: Request,
    db: Session,
):

    user_identity: str = "i"

    user_password: str = "top_secret_area_51"

    from passlib.hash import md5_crypt

    encrypt_pass = md5_crypt.hash(user_password)

    # get user email from request

    try:
        param_obj = dict(request.query_params)

        not_found_page = "https://mayson.dev/not-found"
        user_identity = param_obj.get(
            "user_email", "no-user-identity-received-from-backend"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == user_identity))
    has_a_record = query.count() > 0

    if has_a_record:
        pass

    else:

        record_to_be_added = {"email": user_identity, "password": encrypt_pass}
        new_users = models.Users(**record_to_be_added)
        db.add(new_users)
        db.commit()
        db.refresh(new_users)
        post_user_record = new_users.to_dict()

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == user_identity))

    user_record = query.first()

    user_record = (
        (
            user_record.to_dict()
            if hasattr(user_record, "to_dict")
            else vars(user_record)
        )
        if user_record
        else user_record
    )

    import jwt
    from datetime import timezone

    secret_key = """mxd-TmeQtGR1AiYhNDLakX0gPFknKrdtEoLSTruiBDc="""
    bs_jwt_payload = {
        "exp": int(datetime.now(timezone.utc).timestamp() + 86400),
        "data": user_record,
    }

    generated_jwt = jwt.encode(bs_jwt_payload, secret_key, algorithm="HS256")

    # define client

    try:
        request_token = generated_jwt or "no-generated-jwt"
        request_provider = param_obj.get("provider", "no-provider-from-backend")
        final_url = f'{param_obj.get("frontend-redirect", not_found_page)}?token={request_token}&provider={request_provider}'

        return RedirectResponse(url=final_url)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"message": "success_response"},
    }
    return res


async def post_platform_auth_package_mayson_auth_user_login(
    request: Request,
    db: Session,
    raw_data: schemas.PostPlatformAuthPackageMaysonAuthUserLogin,
):
    email: str = raw_data.email
    password: str = raw_data.password

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    oneRecord = query.first()

    oneRecord = (
        (oneRecord.to_dict() if hasattr(oneRecord, "to_dict") else vars(oneRecord))
        if oneRecord
        else oneRecord
    )

    if oneRecord:
        from passlib.hash import md5_crypt

        password_hash_mayson = oneRecord["password"]
        password_valid = md5_crypt.verify(password, password_hash_mayson)
        if password_valid:
            validated_password = True
        else:
            validated_password = False
    else:
        validated_password = False

    login_status: str = "Login initiated"

    if validated_password:

        login_status = "Login success"

    else:

        raise HTTPException(status_code=401, detail="Bad credentials.")

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    user_record = query.first()

    user_record = (
        (
            user_record.to_dict()
            if hasattr(user_record, "to_dict")
            else vars(user_record)
        )
        if user_record
        else user_record
    )

    import jwt
    from datetime import timezone

    secret_key = """mxd-TmeQtGR1AiYhNDLakX0gPFknKrdtEoLSTruiBDc="""
    bs_jwt_payload = {
        "exp": int(datetime.now(timezone.utc).timestamp() + 86400),
        "data": user_record,
    }

    generated_jwt = jwt.encode(bs_jwt_payload, secret_key, algorithm="HS256")

    login_status = "Login successful"

    res = {
        "status": 200,
        "message": "Login successful",
        "data": {"jwt": generated_jwt, "login_status": login_status},
    }
    return res


async def get_upvotes(
    request: Request,
    db: Session,
):

    query = db.query(models.Upvotes)

    upvotes_all = query.all()
    upvotes_all = (
        [new_data.to_dict() for new_data in upvotes_all] if upvotes_all else upvotes_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"upvotes_all": upvotes_all},
    }
    return res


async def get_upvotes_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Upvotes)
    query = query.filter(and_(models.Upvotes.id == id))

    upvotes_one = query.first()

    upvotes_one = (
        (
            upvotes_one.to_dict()
            if hasattr(upvotes_one, "to_dict")
            else vars(upvotes_one)
        )
        if upvotes_one
        else upvotes_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"upvotes_one": upvotes_one},
    }
    return res


async def post_upvotes(
    request: Request,
    db: Session,
    raw_data: schemas.PostUpvotes,
):
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "idea_id": idea_id,
        "user_id": user_id,
        "created_at_dt": created_at_dt,
    }
    new_upvotes = models.Upvotes(**record_to_be_added)
    db.add(new_upvotes)
    db.commit()
    db.refresh(new_upvotes)
    upvotes_inserted_record = new_upvotes.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"upvotes_inserted_record": upvotes_inserted_record},
    }
    return res


async def put_upvotes_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUpvotesId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.Upvotes)
    query = query.filter(and_(models.Upvotes.id == id))
    upvotes_edited_record = query.first()

    if upvotes_edited_record:
        for key, value in {
            "id": id,
            "idea_id": idea_id,
            "user_id": user_id,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(upvotes_edited_record, key, value)

        db.commit()

        db.refresh(upvotes_edited_record)

        upvotes_edited_record = (
            upvotes_edited_record.to_dict()
            if hasattr(upvotes_edited_record, "to_dict")
            else vars(upvotes_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"upvotes_edited_record": upvotes_edited_record},
    }
    return res


async def delete_user_bookmarks_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserBookmarks)
    query = query.filter(and_(models.UserBookmarks.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        user_bookmarks_deleted = record_to_delete.to_dict()
    else:
        user_bookmarks_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_bookmarks_deleted": user_bookmarks_deleted},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_login_google(
    request: Request,
    db: Session,
):

    # define client

    try:
        import httpx

        async def google_login():
            async with httpx.AsyncClient() as client:
                headers = {
                    "Authorization": "Bearer v4.public.eyJlbWFpbF9pZCI6ICJrZXNoYXYuc2hhcm1hQG5vdm9zdGFjay5jb20iLCAidXNlcl9pZCI6ICI0NGFjNTA2NmRiODE0ZWZjYmI2ZDJlZDY1ZDRiYjk2OCIsICJvcmdfaWQiOiAiTkEiLCAic3RhdGUiOiAic2lnbnVwIiwgInJvbGVfbmFtZSI6ICJOQSIsICJyb2xlX2lkIjogIk5BIiwgInBsYW5faWQiOiAiMTAxIiwgImFjY291bnRfdmVyaWZpZWQiOiAiMSIsICJhY2NvdW50X3N0YXR1cyI6ICIwIiwgInVzZXJfbmFtZSI6ICI0NGFjNTA2NmRiODE0ZWZjYmI2ZDJlZDY1ZDRiYjk2OCIsICJzaWdudXBfcXVlc3Rpb24iOiAzLCAidG9rZW5fbGltaXQiOiBudWxsLCAidG9rZW5fdHlwZSI6ICJhY2Nlc3MiLCAiZXhwIjogMTc4MTU5NTczNCwgImV4cGlyeV90aW1lIjogMTc4MTU5NTczNH1DIaVq6hoYli5nkVLbmMLG1DyyMJerlFrKH0y5KFG-ruIzl9MWhWo7uyuwxklwbZ4H8wXq5nAfSmmQ3n5gmMQB",
                    "Content-Type": "application/json",
                }

                res = await client.get(
                    "https://api-release.beemerbenzbentley.site/sigma/api/v1/sso/auth/google/login?collection_id=coll_7681049e6a2d493387b171e243fee5d7",
                    headers=headers,
                )

            res.raise_for_status()

            try:
                response_obj = dict(res.json())
                final_url = response_obj.get("value")
                return final_url
            except Exception as e:
                return f"https://mayson.dev/not-found?reason={str(e)}"

        return RedirectResponse(url=await google_login())
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"message": "success_response"},
    }
    return res


async def get_user_profiles(
    request: Request,
    db: Session,
):

    query = db.query(models.UserProfiles)

    user_profiles_all = query.all()
    user_profiles_all = (
        [new_data.to_dict() for new_data in user_profiles_all]
        if user_profiles_all
        else user_profiles_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_profiles_all": user_profiles_all},
    }
    return res


async def get_user_profiles_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserProfiles)
    query = query.filter(and_(models.UserProfiles.id == id))

    user_profiles_one = query.first()

    user_profiles_one = (
        (
            user_profiles_one.to_dict()
            if hasattr(user_profiles_one, "to_dict")
            else vars(user_profiles_one)
        )
        if user_profiles_one
        else user_profiles_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_profiles_one": user_profiles_one},
    }
    return res


async def post_user_profiles(
    request: Request,
    db: Session,
    raw_data: schemas.PostUserProfiles,
):
    user_id: Union[int, float] = raw_data.user_id
    bio: str = raw_data.bio
    skills: str = raw_data.skills
    avatar_url: str = raw_data.avatar_url
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    record_to_be_added = {
        "bio": bio,
        "skills": skills,
        "user_id": user_id,
        "avatar_url": avatar_url,
        "created_at_dt": created_at_dt,
    }
    new_user_profiles = models.UserProfiles(**record_to_be_added)
    db.add(new_user_profiles)
    db.commit()
    db.refresh(new_user_profiles)
    user_profiles_inserted_record = new_user_profiles.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_profiles_inserted_record": user_profiles_inserted_record},
    }
    return res


async def put_user_profiles_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutUserProfilesId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    bio: str = raw_data.bio
    skills: str = raw_data.skills
    avatar_url: str = raw_data.avatar_url
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)

    query = db.query(models.UserProfiles)
    query = query.filter(and_(models.UserProfiles.id == id))
    user_profiles_edited_record = query.first()

    if user_profiles_edited_record:
        for key, value in {
            "id": id,
            "bio": bio,
            "skills": skills,
            "user_id": user_id,
            "avatar_url": avatar_url,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(user_profiles_edited_record, key, value)

        db.commit()

        db.refresh(user_profiles_edited_record)

        user_profiles_edited_record = (
            user_profiles_edited_record.to_dict()
            if hasattr(user_profiles_edited_record, "to_dict")
            else vars(user_profiles_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_profiles_edited_record": user_profiles_edited_record},
    }
    return res


async def delete_user_profiles_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.UserProfiles)
    query = query.filter(and_(models.UserProfiles.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        user_profiles_deleted = record_to_delete.to_dict()
    else:
        user_profiles_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"user_profiles_deleted": user_profiles_deleted},
    }
    return res


async def get_notifications(
    request: Request,
    db: Session,
):

    query = db.query(models.Notifications)

    notifications_all = query.all()
    notifications_all = (
        [new_data.to_dict() for new_data in notifications_all]
        if notifications_all
        else notifications_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"notifications_all": notifications_all},
    }
    return res


async def get_notifications_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Notifications)
    query = query.filter(and_(models.Notifications.id == id))

    notifications_one = query.first()

    notifications_one = (
        (
            notifications_one.to_dict()
            if hasattr(notifications_one, "to_dict")
            else vars(notifications_one)
        )
        if notifications_one
        else notifications_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"notifications_one": notifications_one},
    }
    return res


async def post_notifications(
    request: Request,
    db: Session,
    raw_data: schemas.PostNotifications,
):
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    type: str = raw_data.type
    is_read: Union[int, float] = raw_data.is_read
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)
    read_at_dt: str = convert_to_datetime(raw_data.read_at_dt)

    record_to_be_added = {
        "type": type,
        "idea_id": idea_id,
        "is_read": is_read,
        "user_id": user_id,
        "read_at_dt": read_at_dt,
        "created_at_dt": created_at_dt,
    }
    new_notifications = models.Notifications(**record_to_be_added)
    db.add(new_notifications)
    db.commit()
    db.refresh(new_notifications)
    notifications_inserted_record = new_notifications.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"notifications_inserted_record": notifications_inserted_record},
    }
    return res


async def put_notifications_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutNotificationsId,
):
    id: str = raw_data.id
    user_id: Union[int, float] = raw_data.user_id
    idea_id: Union[int, float] = raw_data.idea_id
    type: str = raw_data.type
    is_read: Union[int, float] = raw_data.is_read
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)
    read_at_dt: str = convert_to_datetime(raw_data.read_at_dt)

    query = db.query(models.Notifications)
    query = query.filter(and_(models.Notifications.id == id))
    notifications_edited_record = query.first()

    if notifications_edited_record:
        for key, value in {
            "id": id,
            "type": type,
            "idea_id": idea_id,
            "is_read": is_read,
            "user_id": user_id,
            "read_at_dt": read_at_dt,
            "created_at_dt": created_at_dt,
        }.items():
            setattr(notifications_edited_record, key, value)

        db.commit()

        db.refresh(notifications_edited_record)

        notifications_edited_record = (
            notifications_edited_record.to_dict()
            if hasattr(notifications_edited_record, "to_dict")
            else vars(notifications_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"notifications_edited_record": notifications_edited_record},
    }
    return res


async def delete_notifications_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Notifications)
    query = query.filter(and_(models.Notifications.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        notifications_deleted = record_to_delete.to_dict()
    else:
        notifications_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"notifications_deleted": notifications_deleted},
    }
    return res


async def delete_upvotes_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Upvotes)
    query = query.filter(and_(models.Upvotes.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        upvotes_deleted = record_to_delete.to_dict()
    else:
        upvotes_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"upvotes_deleted": upvotes_deleted},
    }
    return res


async def get_ideas(
    request: Request,
    db: Session,
):

    query = db.query(models.Ideas)

    ideas_all = query.all()
    ideas_all = (
        [new_data.to_dict() for new_data in ideas_all] if ideas_all else ideas_all
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"ideas_all": ideas_all},
    }
    return res


async def get_ideas_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Ideas)
    query = query.filter(and_(models.Ideas.id == id))

    ideas_one = query.first()

    ideas_one = (
        (ideas_one.to_dict() if hasattr(ideas_one, "to_dict") else vars(ideas_one))
        if ideas_one
        else ideas_one
    )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"ideas_one": ideas_one},
    }
    return res


async def post_ideas(
    request: Request,
    db: Session,
    raw_data: schemas.PostIdeas,
):
    title: str = raw_data.title
    description: str = raw_data.description
    problem_statement: str = raw_data.problem_statement
    solution: str = raw_data.solution
    target_market: str = raw_data.target_market
    stage: str = raw_data.stage
    upvote_count: Union[int, float] = raw_data.upvote_count
    author_id: Union[int, float] = raw_data.author_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)
    updated_at_dt: str = convert_to_datetime(raw_data.updated_at_dt)

    record_to_be_added = {
        "stage": stage,
        "title": title,
        "solution": solution,
        "author_id": author_id,
        "description": description,
        "upvote_count": upvote_count,
        "created_at_dt": created_at_dt,
        "target_market": target_market,
        "updated_at_dt": updated_at_dt,
        "problem_statement": problem_statement,
    }
    new_ideas = models.Ideas(**record_to_be_added)
    db.add(new_ideas)
    db.commit()
    db.refresh(new_ideas)
    ideas_inserted_record = new_ideas.to_dict()

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"ideas_inserted_record": ideas_inserted_record},
    }
    return res


async def put_ideas_id(
    request: Request,
    db: Session,
    raw_data: schemas.PutIdeasId,
):
    id: str = raw_data.id
    title: str = raw_data.title
    description: str = raw_data.description
    problem_statement: str = raw_data.problem_statement
    solution: str = raw_data.solution
    target_market: str = raw_data.target_market
    stage: str = raw_data.stage
    upvote_count: Union[int, float] = raw_data.upvote_count
    author_id: Union[int, float] = raw_data.author_id
    created_at_dt: str = convert_to_datetime(raw_data.created_at_dt)
    updated_at_dt: str = convert_to_datetime(raw_data.updated_at_dt)

    query = db.query(models.Ideas)
    query = query.filter(and_(models.Ideas.id == id))
    ideas_edited_record = query.first()

    if ideas_edited_record:
        for key, value in {
            "id": id,
            "stage": stage,
            "title": title,
            "solution": solution,
            "author_id": author_id,
            "description": description,
            "upvote_count": upvote_count,
            "created_at_dt": created_at_dt,
            "target_market": target_market,
            "updated_at_dt": updated_at_dt,
            "problem_statement": problem_statement,
        }.items():
            setattr(ideas_edited_record, key, value)

        db.commit()

        db.refresh(ideas_edited_record)

        ideas_edited_record = (
            ideas_edited_record.to_dict()
            if hasattr(ideas_edited_record, "to_dict")
            else vars(ideas_edited_record)
        )

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"ideas_edited_record": ideas_edited_record},
    }
    return res


async def delete_ideas_id(
    request: Request,
    db: Session,
    id: Union[int, float],
):

    query = db.query(models.Ideas)
    query = query.filter(and_(models.Ideas.id == id))

    record_to_delete = query.first()
    if record_to_delete:
        db.delete(record_to_delete)
        db.commit()
        ideas_deleted = record_to_delete.to_dict()
    else:
        ideas_deleted = record_to_delete

    res = {
        "status": 200,
        "message": "This is the default message.",
        "data": {"ideas_deleted": ideas_deleted},
    }
    return res


async def get_platform_auth_package_mayson_sso_auth_me(
    request: Request,
    db: Session,
):

    # get auth header

    try:
        auth_header = request.headers.get("authorization")
        auth_header = (
            auth_header[7:]
            if auth_header and auth_header.lower().startswith("bearer ")
            else auth_header
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    import jwt

    try:
        user_profile = jwt.decode(
            auth_header,
            """mxd-TmeQtGR1AiYhNDLakX0gPFknKrdtEoLSTruiBDc=""",
            algorithms=["HS256"],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token.")

    # profile_data = user_profile["data"]

    try:
        profile_data = user_profile["data"]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

    res = {
        "status": 200,
        "message": "The request has been successfully processed",
        "data": {"user_profile": profile_data},
    }
    return res


async def post_platform_auth_package_mayson_auth_user_register(
    request: Request,
    db: Session,
    raw_data: schemas.PostPlatformAuthPackageMaysonAuthUserRegister,
):
    email: str = raw_data.email
    password: str = raw_data.password

    query = db.query(models.Users)
    query = query.filter(and_(models.Users.email == email))

    existing_record = query.first()

    existing_record = (
        (
            existing_record.to_dict()
            if hasattr(existing_record, "to_dict")
            else vars(existing_record)
        )
        if existing_record
        else existing_record
    )

    if existing_record:

        raise HTTPException(status_code=400, detail="User already exists.")
    else:
        pass

    from passlib.hash import md5_crypt

    encrypt_pass = md5_crypt.hash(password)

    record_to_be_added = {"email": email, "password": encrypt_pass}
    new_users = models.Users(**record_to_be_added)
    db.add(new_users)
    db.commit()
    db.refresh(new_users)
    post_user_record = new_users.to_dict()

    res = {"status": 200, "message": "User registered successfully", "data": {}}
    return res
