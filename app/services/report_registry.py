# # app/services/report_registry.py
# # ═══════════════════════════════════════════════════════════════════
# # One ReportDef per report category. This is the ONLY file that knows
# # about your CRM models. Everything else (filters, sorting, summary,
# # charts, CSV/XLSX/PDF) is generic and driven by these definitions.
# #
# # !! Every model_path / attr below is an ASSUMPTION. Open your real
# # !! models (step 1 of your plan) and fix names before running.
# #
# # Security: only attributes listed here can be selected, sorted or
# # filtered, so users can never ask for arbitrary columns.
# # ═══════════════════════════════════════════════════════════════════
# from __future__ import annotations
# from dataclasses import dataclass
# from typing import Optional, Tuple


# @dataclass(frozen=True)
# class Col:
#     key: str                 # name used by the API / frontend
#     label: str               # header text
#     attr: str                # model attribute; "account.name" follows a relationship
#     type: str = "text"       # text | number | money | date | status
#     default: bool = True     # shown when the user hasn't picked columns


# @dataclass(frozen=True)
# class ReportDef:
#     key: str
#     label: str
#     model_path: str                      # "app.models.deal:Deal"
#     columns: Tuple[Col, ...]
#     date_attr: str = "created_at"        # column the date filter applies to
#     owner_attr: Optional[str] = "owner_id"
#     status_attr: Optional[str] = "status"
#     search_attrs: Tuple[str, ...] = ()   # columns the free-text search hits
#     sum_attr: Optional[str] = None       # money column totalled in the summary
#     sum_label: str = "Total value"
#     default_sort: str = "created_at"
#     tenant_attr: str = "tenant_id"
#     default_filters: Optional[dict] = None  # applied when the category is opened, e.g. won only


# REPORTS: dict[str, ReportDef] = {}


# def _reg(d: ReportDef) -> None:
#     REPORTS[d.key] = d


# _reg(ReportDef(
#     key="accounts_contacts", label="Account and contact reports",
#     model_path="app.models.contact:Contact",
#     columns=(
#         Col("name", "Name", "name"), Col("email", "Email", "email"),
#         Col("phone", "Phone", "phone"), Col("account", "Account", "account.name"),
#         Col("status", "Status", "status", "status"),
#         Col("owner", "Owner ID", "owner_id", "number", False),
#         Col("created", "Created", "created_at", "date"),
#     ),
#     search_attrs=("name", "email", "phone"),
# ))

# _reg(ReportDef(
#     key="deals", label="Deal reports", model_path="app.models.deal:Deal",
#     columns=(
#         Col("name", "Deal", "name"), Col("account", "Account", "account.name"),
#         Col("amount", "Amount", "amount", "money"), Col("stage", "Stage", "stage", "status"),
#         Col("close", "Expected close", "expected_close_date", "date"),
#         Col("owner", "Owner ID", "owner_id", "number", False),
#         Col("created", "Created", "created_at", "date"),
#     ),
#     status_attr="stage", search_attrs=("name",), sum_attr="amount", sum_label="Won value",
#     # "Deal reports" opens showing WON records only. The value must match your DB
#     # exactly (case-insensitive), e.g. "won" vs "closed_won".
#     default_filters={"status": "won", "date_preset": "all_time"},
# ))

# _reg(ReportDef(
#     key="campaigns", label="Campaign reports", model_path="app.models.campaign:Campaign",
#     columns=(
#         Col("name", "Campaign", "name"), Col("type", "Type", "type"),
#         Col("status", "Status", "status", "status"), Col("budget", "Budget", "budget", "money"),
#         Col("start", "Start", "start_date", "date"), Col("end", "End", "end_date", "date"),
#         Col("created", "Created", "created_at", "date", False),
#     ),
#     search_attrs=("name", "type"), sum_attr="budget", sum_label="Total budget",
# ))

# _reg(ReportDef(
#     key="products", label="Product reports", model_path="app.models.product:Product",
#     columns=(
#         Col("name", "Product", "name"), Col("sku", "SKU", "sku"),
#         Col("category", "Category", "category"), Col("price", "Price", "price", "money"),
#         Col("stock", "Stock", "stock_quantity", "number"),
#         Col("status", "Status", "status", "status"),
#         Col("created", "Created", "created_at", "date", False),
#     ),
#     owner_attr=None, search_attrs=("name", "sku", "category"),
# ))

# _reg(ReportDef(
#     key="vendors", label="Vendor reports", model_path="app.models.vendor:Vendor",
#     columns=(
#         Col("name", "Vendor", "name"), Col("email", "Email", "email"),
#         Col("phone", "Phone", "phone"), Col("category", "Category", "category"),
#         Col("status", "Status", "status", "status"),
#         Col("created", "Created", "created_at", "date"),
#     ),
#     search_attrs=("name", "email", "category"),
# ))

# _reg(ReportDef(
#     key="quotes", label="Quote reports", model_path="app.models.quote:Quote",
#     columns=(
#         Col("number", "Quote #", "quote_number"), Col("account", "Account", "account.name"),
#         Col("total", "Total", "total", "money"), Col("status", "Status", "status", "status"),
#         Col("valid_until", "Valid until", "valid_until", "date"),
#         Col("owner", "Owner ID", "owner_id", "number", False),
#         Col("created", "Created", "created_at", "date"),
#     ),
#     search_attrs=("quote_number",), sum_attr="total", sum_label="Quoted value",
# ))

# _reg(ReportDef(
#     key="invoices", label="Invoice reports", model_path="app.models.invoice:Invoice",
#     columns=(
#         Col("number", "Invoice #", "invoice_number"), Col("account", "Account", "account.name"),
#         Col("total", "Total", "total", "money"), Col("status", "Status", "status", "status"),
#         Col("due", "Due date", "due_date", "date"),
#         Col("created", "Created", "created_at", "date"),
#     ),
#     owner_attr=None, search_attrs=("invoice_number",), sum_attr="total", sum_label="Invoiced value",
# ))

# _reg(ReportDef(
#     key="meetings", label="Meeting reports", model_path="app.models.meeting:Meeting",
#     columns=(
#         Col("title", "Meeting", "title"), Col("start", "Starts", "start_time", "date"),
#         Col("location", "Location", "location"), Col("status", "Status", "status", "status"),
#         Col("owner", "Owner ID", "owner_id", "number", False),
#     ),
#     date_attr="start_time", search_attrs=("title", "location"), default_sort="start_time",
# ))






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
