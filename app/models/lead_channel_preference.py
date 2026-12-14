
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class LeadChannelPreference(Base):
    __tablename__ = "lead_channel_preferences"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    channel = Column(
        String(30),
        nullable=False,
    )

    consent_status = Column(
        String(30),
        nullable=False,
        default="unknown",
        server_default="unknown",
    )

    consent_source = Column(
        String(100),
        nullable=True,
    )

    consent_updated_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    consent_updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    notes = Column(
        Text,
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "lead_id",
            "channel",
            name="uq_lead_channel_preference",
        ),
        Index(
            "ix_lead_channel_preferences_tenant_channel_status",
            "tenant_id",
            "channel",
            "consent_status",
        ),
    )


class LeadChannelPreferenceHistory(Base):
    __tablename__ = "lead_channel_preference_history"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    preference_id = Column(
        Integer,
        ForeignKey(
            "lead_channel_preferences.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    channel = Column(
        String(30),
        nullable=False,
    )

    previous_status = Column(
        String(30),
        nullable=True,
    )

    new_status = Column(
        String(30),
        nullable=False,
    )

    consent_source = Column(
        String(100),
        nullable=True,
    )

    changed_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    notes = Column(
        Text,
        nullable=True,
    )

    changed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_lead_channel_preference_history_tenant_lead",
            "tenant_id",
            "lead_id",
        ),
    )
