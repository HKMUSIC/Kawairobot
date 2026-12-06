from __future__ import annotations

import json
from datetime import datetime, timezone

import firebase_admin
from firebase_admin import credentials, firestore_async
from google.cloud import firestore as gfs

from .config import Config

Increment = gfs.Increment
ArrayUnion = gfs.ArrayUnion
transactional = gfs.async_transactional

_client = None


def init_firestore(cfg: Config) -> None:
    global _client
    if cfg.firebase_credentials_json:
        cred = credentials.Certificate(json.loads(cfg.firebase_credentials_json))
    elif cfg.firebase_credentials_path:
        cred = credentials.Certificate(cfg.firebase_credentials_path)
    else:
        cred = credentials.ApplicationDefault()
    firebase_admin.initialize_app(cred)
    _client = firestore_async.client()


def db():
    if _client is None:
        raise RuntimeError("Firestore not initialised")
    return _client


def col(name: str):
    return db().collection(name)


def now() -> datetime:
    return datetime.now(timezone.utc)
