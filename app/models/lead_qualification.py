
import uuid

from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func

from app.db.database import Base


class LeadQualificationForm(Base):
    __tablename__ = "lead_qualification_forms"

    id = Column(Integer, primary_key=True, index=True)

    # Identifies the logical form across its versions
    form_group_id = Column(
        UUID(as_uuid=True),
        nullable=False,
        default=uuid.uuid4,
        index=True,
    )

    # NULL = global default template managed by Super Admin
    # Non-NULL = tenant-specific form
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    industry = Column(String(100), nullable=False)
    form_name = Column(String(200), nullable=False)

    # Dynamic form field definitions
    fields = Column(JSONB, nullable=False, default=list)

    # Each customization creates a new version
    version = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True)

    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        # A form group cannot have duplicate versions
        UniqueConstraint(
            "form_group_id",
            "version",
            name="uq_lead_qualification_form_group_version",
        ),

        # Only one active version per logical form
        Index(
            "uq_lead_qualification_active_form_group",
            "form_group_id",
            unique=True,
            postgresql_where=(is_active.is_(True)),
        ),
    )


class LeadQualificationResponse(Base):
    __tablename__ = "lead_qualification_responses"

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

    form_id = Column(
        Integer,
        ForeignKey("lead_qualification_forms.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Preserve the exact form version used for submission
    form_version = Column(Integer, nullable=False)

    # Submitted values stored using stable field keys
    answers = Column(JSONB, nullable=False, default=dict)

    submitted_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    submitted_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_lead_qualification_responses_lead_submitted",
            "lead_id",
            "submitted_at",
        ),
        Index(
            "ix_lead_qualification_responses_tenant_lead",
            "tenant_id",
            "lead_id",
        ),
    )
