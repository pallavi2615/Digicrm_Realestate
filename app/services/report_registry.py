
# app/services/report_registry.py
# ================================================================
# Central registry for all supported CRM report categories.
# All model paths and attributes below are mapped to the actual
# SQLAlchemy models in the backend.
#
# Generic report filtering, sorting, summaries, charts and exports
# are driven by these definitions.
#
# Security: only attributes listed here can be selected, sorted
# or filtered by the report service.
# ================================================================

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Col:
    key: str
    label: str
    attr: str
    type: str = "text"
    default: bool = True


@dataclass(frozen=True)
class ReportDef:
    key: str
    label: str
    model_path: str
    columns: Tuple[Col, ...]
    date_attr: str = "created_at"
    owner_attr: Optional[str] = "owner_id"
    status_attr: Optional[str] = "status"
    search_attrs: Tuple[str, ...] = ()
    sum_attr: Optional[str] = None
    sum_label: str = "Total value"
    default_sort: str = "created_at"
    tenant_attr: str = "tenant_id"
    default_filters: Optional[dict] = None


REPORTS: dict[str, ReportDef] = {}


def _reg(d: ReportDef) -> None:
    REPORTS[d.key] = d


# ================================================================
# 1. ACCOUNTS AND CONTACTS
# Source: app.models.contact.Contact
# ================================================================

_reg(ReportDef(
    key="accounts_contacts",
    label="Account and contact reports",
    model_path="app.models.contact:Contact",
    columns=(
        Col("first_name", "First Name", "first_name"),
        Col("last_name", "Last Name", "last_name"),
        Col("email", "Email", "email"),
        Col("phone", "Phone", "phone"),
        Col("company_id", "Company ID", "company_id", "number"),
        Col("designation", "Designation", "designation"),
        Col("status", "Status", "status", "status"),
        Col("owner", "Owner ID", "owner_id", "number", False),
        Col("created", "Created", "created_at", "date"),
    ),
    date_attr="created_at",
    owner_attr="owner_id",
    status_attr="status",
    search_attrs=("first_name", "last_name", "email", "phone"),
    default_sort="created_at",
))


# ================================================================
# 2. DEALS
# Source: app.models.lead.Lead
# Business rule: Deals are Leads whose status is Won.
# ================================================================

_reg(ReportDef(
    key="deals",
    label="Deal reports",
    model_path="app.models.lead:Lead",
    columns=(
        Col("name", "Deal / Lead", "name"),
        Col("company", "Company", "company_name"),
        Col("email", "Email", "email"),
        Col("amount", "Won Value", "estimated_value", "money"),
        Col("status", "Status", "status", "status"),
        Col("close", "Expected Close Date", "expected_close_date", "date"),
        Col("owner", "Assigned To", "assigned_to", "number", False),
        Col("created", "Created", "created_at", "date"),
    ),
    date_attr="created_at",
    owner_attr="assigned_to",
    status_attr="status",
    search_attrs=("name", "company_name", "email"),
    sum_attr="estimated_value",
    sum_label="Total Won Value",
    default_sort="created_at",
    default_filters={
        "status": "won",
        "date_preset": "all_time",
    },
))


# ================================================================
# 3. CAMPAIGNS
# Source: app.models.lead_source.LeadCampaign
# ================================================================

_reg(ReportDef(
    key="campaigns",
    label="Campaign reports",
    model_path="app.models.lead_source:LeadCampaign",
    columns=(
        Col("name", "Campaign", "name"),
        Col("code", "Campaign Code", "code"),
        Col("budget", "Budget", "budget", "money"),
        Col("channel", "Channel ID", "channel_id"),
        Col("status", "Active", "is_active", "status"),
        Col("created", "Created", "created_at", "date"),
    ),
    date_attr="created_at",
    owner_attr=None,
    status_attr=None,
    search_attrs=("name", "code"),
    sum_attr="budget",
    sum_label="Total Campaign Budget",
    default_sort="created_at",
))


# ================================================================
# 4. QUOTES
# Source: app.models.proposal.Proposal
# Proposals are used as the source for Quote reports.
# ================================================================

_reg(ReportDef(
    key="quotes",
    label="Quote reports",
    model_path="app.models.proposal:Proposal",
    columns=(
        Col("title", "Quote / Proposal", "title"),
        Col("lead", "Lead", "lead_name"),
        Col("company", "Company", "company_name"),
        Col("amount", "Amount", "amount", "money"),
        Col("currency", "Currency", "currency"),
        Col("status", "Status", "status", "status"),
        Col("valid_until", "Valid Until", "valid_until", "date"),
        Col("owner", "Created By", "created_by", "number", False),
        Col("created", "Created", "created_at", "date"),
    ),
    date_attr="created_at",
    owner_attr="created_by",
    status_attr="status",
    search_attrs=("title", "lead_name", "company_name"),
    sum_attr="amount",
    sum_label="Total Quoted Value",
    default_sort="created_at",
))


# ================================================================
# 5. INVOICES
# Source: app.models.agency.Invoice
# ================================================================

_reg(ReportDef(
    key="invoices",
    label="Invoice reports",
    model_path="app.models.agency:Invoice",
    columns=(
        Col("number", "Invoice Number", "number"),
        Col("client_id", "Client ID", "client_id", "number"),
        Col("amount", "Amount", "amount", "money"),
        Col("currency", "Currency", "currency"),
        Col("status", "Status", "status", "status"),
        Col("issued", "Issued At", "issued_at", "date"),
        Col("due", "Due At", "due_at", "date"),
        Col("paid", "Paid At", "paid_at", "date"),
    ),
    date_attr="issued_at",
    owner_attr=None,
    status_attr="status",
    search_attrs=("number", "status"),
    sum_attr="amount",
    sum_label="Total Invoiced Value",
    default_sort="issued_at",
))


# ================================================================
# 6. MEETINGS
# Source: app.models.meeting.Meeting
# ================================================================

_reg(ReportDef(
    key="meetings",
    label="Meeting reports",
    model_path="app.models.meeting:Meeting",
    columns=(
        Col("title", "Meeting", "title"),
        Col("start", "Scheduled At", "scheduled_at", "date"),
        Col("duration", "Duration (Minutes)", "duration_minutes", "number"),
        Col("location", "Location", "location"),
        Col("type", "Meeting Type", "meeting_type"),
        Col("status", "Status", "status", "status"),
        Col("owner", "Created By", "created_by", "number", False),
        Col("created", "Created", "created_at", "date"),
    ),
    date_attr="scheduled_at",
    owner_attr="created_by",
    status_attr="status",
    search_attrs=("title", "location", "meeting_type"),
    default_sort="scheduled_at",
))
