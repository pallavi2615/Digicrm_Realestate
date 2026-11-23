"""app/models/role.py — maps the existing `roles` table."""


from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.db.database import Base


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False, index=True)  # slug, immutable
    label = Column(String(100))
    description = Column(Text)
    level = Column(Integer, default=0)
    # list of "module:action" strings, e.g. ["leads:view", "leads:create"]
    permissions = Column(JSONB, default=list, server_default="[]")
    created_at = Column(DateTime, server_default=func.now())