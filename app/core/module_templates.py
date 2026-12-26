"""
Module templates — defines which features belong to which module.
Add/remove features here; they auto-propagate to all tenants.
"""

MODULE_TEMPLATES = {
    "products": {
        "name": "Products",
        "description": "Tenant product catalogue, categories, quotes, orders and commissions",
        "icon": "Package",
        "features": [
            {"key": "products_dashboard", "label": "Product Sales", "route": "/productsales", "icon": "LayoutDashboard"},
            {"key": "product_catalogue", "label": "Products", "route": "/productsales/products", "icon": "Package"},
            {"key": "product_categories", "label": "Product Categories", "route": "/productsales/categories", "icon": "Tags"},
            {"key": "product_orders", "label": "Quotes & Orders", "route": "/productsales/orders", "icon": "FileText"},
            {"key": "product_commissions", "label": "Commissions", "route": "/productsales/commissions", "icon": "Coins"},
            {"key": "product_settings", "label": "Product Settings", "route": "/productsales/settings", "icon": "Settings"},
        ],
    },
    "crm_core": {
        "name": "CRM Core",
        "description": "Contacts, accounts and custom fields",
        "icon": "Users",
        "features": [
            {"key": "leads",     "label": "Leads",     "route": "/leads",     "icon": "Users"},
            {"key": "contacts",  "label": "Contacts",  "route": "/contacts",  "icon": "UserCircle"},
            {"key": "companies", "label": "Companies", "route": "/companies", "icon": "Building2"},
            {"key": "calendar",  "label": "Calendar",  "route": "/calendar",  "icon": "Calendar"},
        ],
    },
    "sales_pipeline": {
        "name": "Sales Pipeline",
        "description": "Opportunities, stages and quotations",
        "icon": "KanbanSquare",
        "features": [
            {"key": "pipeline", "label": "Pipeline", "route": "/pipeline", "icon": "KanbanSquare"},
        ],
    },
    "campaigns_forms": {
        "name": "Campaigns & Forms",
        "description": "Enquiries, lead sources and campaigns",
        "icon": "Megaphone",
        "features": [
            {"key": "campaigns",    "label": "Campaigns",    "route": "/campaigns",    "icon": "Megaphone"},
            {"key": "lead_sources", "label": "Lead Sources", "route": "/lead-sources", "icon": "TrendingUp"},
        ],
    },
    "whatsapp_communications": {
        "name": "WhatsApp & Communications",
        "description": "Click-to-send drafts",
        "icon": "MessageCircle",
        "features": [
            {"key": "whatsapp", "label": "WhatsApp", "route": "/whatsapp", "icon": "MessageCircle"},
        ],
    },
    "workflow_automation": {
        "name": "Workflow Automation",
        "description": "Stage actions, approvals and follow-ups",
        "icon": "Zap",
        "features": [
            {"key": "automations", "label": "Automation", "route": "/automation", "icon": "Zap"},
            {"key": "followups",   "label": "Follow-ups", "route": "/followups",  "icon": "Clock"},
            {"key": "tasks",       "label": "Tasks",      "route": "/tasks",      "icon": "CheckSquare"},
            {"key": "meetings",    "label": "Meetings",   "route": "/meetings",   "icon": "Video"},
        ],
    },
    "customer_support": {
        "name": "Customer Support",
        "description": "Tickets, queues and policy review",
        "icon": "LifeBuoy",
        "features": [
            {"key": "tickets", "label": "Tickets", "route": "/tickets", "icon": "LifeBuoy"},
        ],
    },
    "partner_management": {
        "name": "Partner Management",
        "description": "Partners, commissions and payouts",
        "icon": "Handshake",
        "features": [
            {"key": "partners", "label": "Partners", "route": "/partners", "icon": "Handshake"},
        ],
    },
    "reports_analytics": {
        "name": "Reports & Analytics",
        "description": "Dashboards, reports and exports",
        "icon": "BarChart3",
        "features": [
            {"key": "reports", "label": "Reports", "route": "/reports", "icon": "BarChart3"},
        ],
    },
    "finance_billing": {
        "name": "Finance & Billing",
        "description": "Invoices, ledger and payments",
        "icon": "Wallet",
        "features": [
            {"key": "invoices", "label": "Invoices", "route": "/invoices", "icon": "FileText"},
            {"key": "payments", "label": "Payments", "route": "/payments", "icon": "CreditCard"},
            {"key": "cashflow", "label": "Cash Flow","route": "/cashflow", "icon": "IndianRupee"},
        ],
    },
    "documents_approvals": {
        "name": "Documents & Approvals",
        "description": "Proposals, contracts and approvals",
        "icon": "FileText",
        "features": [
            {"key": "proposals", "label": "Proposals", "route": "/proposals", "icon": "FileText"},
            {"key": "contracts", "label": "Contracts", "route": "/contracts", "icon": "FileSignature"},
        ],
    },
    "industry_workspace": {
        "name": "Industry Workspace",
        "description": "Industry templates and specialist records",
        "icon": "Factory",
        "features": [
            {"key": "workspace", "label": "Industry Workspace", "route": "/workspace", "icon": "Layers"},
        ],
    },
    "ai_agents": {
        "name": "AI Agents",
        "description": "Agent builder and guarded tools",
        "icon": "Sparkles",
        "features": [
            {"key": "ai_agents", "label": "AI Assistant", "route": "/ai", "icon": "Sparkles"},
        ],
    },
}