from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Date,
    ForeignKey, JSON, Numeric, Boolean
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.db.database import Base
import uuid


# ============================================================
# EDUCATION SETUP (main record per setup request)
# ============================================================
class EducationSetup(Base):
    __tablename__ = "education_setups"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    # Inputs
    business_type = Column(String(50), nullable=False)
    institute_name = Column(String(255))
    city = Column(String(100))
    branches_count = Column(Integer, default=1)
    programs = Column(Text)
    mode = Column(String(20), default="Offline")
    fee_range = Column(String(100))
    notes = Column(Text)
    template_group = Column(String(50))

    # AI output
    plan = Column(JSON, default=dict)
    summary = Column(Text)
    subtype = Column(String(50))

    # Status
    status = Column(String(20), default="draft", index=True)

    # Timestamps
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relationships
    branches = relationship("EduBranch", back_populates="setup", cascade="all, delete-orphan")
    courses = relationship("EduCourse", back_populates="setup", cascade="all, delete-orphan")
    batches = relationship("EduBatch", back_populates="setup", cascade="all, delete-orphan")


# ============================================================
# BRANCHES
# ============================================================
class EduBranch(Base):
    __tablename__ = "edu_branches"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    setup_id = Column(Integer, ForeignKey("education_setups.id", ondelete="CASCADE"), index=True, nullable=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    name = Column(String(255), nullable=False)
    city = Column(String(100))
    address = Column(Text)
    phone = Column(String(20))
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    setup = relationship("EducationSetup", back_populates="branches")


# ============================================================
# COURSES / PROGRAMS
# ============================================================
class EduCourse(Base):
    __tablename__ = "edu_courses"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    setup_id = Column(Integer, ForeignKey("education_setups.id", ondelete="CASCADE"), index=True, nullable=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    name = Column(String(255), nullable=False)
    mode = Column(String(20), default="Offline")
    duration_months = Column(Integer, default=6)
    fee = Column(Numeric(14, 2), default=0)
    description = Column(Text)

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    setup = relationship("EducationSetup", back_populates="courses")


# ============================================================
# BATCHES
# ============================================================
class EduBatch(Base):
    __tablename__ = "edu_batches"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    setup_id = Column(Integer, ForeignKey("education_setups.id", ondelete="CASCADE"), index=True, nullable=True)
    course_id = Column(Integer, ForeignKey("edu_courses.id", ondelete="SET NULL"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("edu_branches.id", ondelete="SET NULL"), nullable=True, index=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    name = Column(String(255), nullable=False)
    timing = Column(String(100))
    start_date = Column(Date)
    end_date = Column(Date)
    capacity = Column(Integer, default=30)
    enrolled = Column(Integer, default=0)

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    setup = relationship("EducationSetup", back_populates="batches")