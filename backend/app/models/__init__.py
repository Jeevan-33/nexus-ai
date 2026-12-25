"""Importing this package registers every table on Base.metadata."""

from app.models.audit import AuditLog, SecurityEvent
from app.models.base import Base
from app.models.business import (
    Dataset,
    IngestionError,
    InventorySnapshot,
    Product,
    SalesRecord,
    Supplier,
)
from app.models.identity import (
    LoginAttempt,
    Membership,
    Organization,
    RefreshToken,
    User,
    UserSession,
)
from app.models.knowledge import Conversation, Document, DocumentChunk, Message
from app.models.ml import MlModel

__all__ = [
    "AuditLog",
    "Base",
    "Conversation",
    "Dataset",
    "Document",
    "DocumentChunk",
    "IngestionError",
    "InventorySnapshot",
    "LoginAttempt",
    "Membership",
    "Message",
    "MlModel",
    "Organization",
    "Product",
    "RefreshToken",
    "SalesRecord",
    "SecurityEvent",
    "Supplier",
    "User",
    "UserSession",
]
