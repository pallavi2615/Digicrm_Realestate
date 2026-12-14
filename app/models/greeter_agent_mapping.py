
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class GreeterAgentMapping(Base):
    """
    Maps a DigiCRM user within a tenant to an existing agent number
    registered in DigiCRM's centrally managed Greeter account.

    Greeter is shared across tenants, so an agent number must not be
    assigned to multiple CRM users, even across different tenants.

    Only Super Admin-managed workflows should create or modify mappings.
    """

    __tablename__ = "greeter_agent_mappings"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Existing phone/agent number registered in the central Greeter account.
    agent_number = Column(String(50), nullable=False)

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Optional non-sensitive provider-specific information.
    metadata_json = Column(
        JSON,
        nullable=False,
        default=dict,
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
        # One mapping record per CRM user in a tenant.
        UniqueConstraint(
            "tenant_id",
            "user_id",
            name="uq_greeter_mapping_tenant_user",
        ),

        # The central Greeter account is shared across tenants.
        # Prevent the same Greeter agent number being assigned twice.
        UniqueConstraint(
            "agent_number",
            name="uq_greeter_mapping_agent_number",
        ),

        Index(
            "ix_greeter_mapping_tenant_active",
            "tenant_id",
            "is_active",
        ),
    )

    def __repr__(self) -> str:
        return (
            "<GreeterAgentMapping("
            f"id={self.id}, "
            f"tenant_id={self.tenant_id}, "
            f"user_id={self.user_id}, "
            f"agent_number={self.agent_number!r}, "
            f"is_active={self.is_active}"
            ")>"
        )
