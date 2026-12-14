from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.db.database import Base


class EmailTemplate(Base):
    """System-wide or tenant-owned email templates.

    A NULL tenant_id identifies a system template. Tenant-created templates
    always carry their owning tenant_id and must be queried with that tenant
    scope. Template HTML is stored as content, never as an executable file.
    """

    __tablename__ = "email_templates"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    name = Column(String(150), nullable=False)
    category = Column(String(80), nullable=True, index=True)
    subject = Column(String(500), nullable=False)
    html_body = Column(Text, nullable=False)
    text_body = Column(Text, nullable=True)

    # JSON list of supported merge-field names, e.g. ["lead_name", "sender_name"].
    available_variables = Column(JSONB, nullable=False, server_default="[]")

    # Uploaded HTML templates are stored as sanitized content in html_body.
    source_filename = Column(String(255), nullable=True)

    is_system = Column(Boolean, nullable=False, default=False, server_default="false")
    is_default = Column(Boolean, nullable=False, default=False, server_default="false")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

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
            "name",
            name="uq_email_templates_tenant_name",
        ),
        Index(
            "ix_email_templates_tenant_active_default",
            "tenant_id",
            "is_active",
            "is_default",
        ),
        Index(
            "ix_email_templates_system_active",
            "is_system",
            "is_active",
        ),
    )
