"""Periodic worker for tenant-owned IMAP inbox synchronization."""

import logging
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.communication_integration import TenantCommunicationIntegration
from app.services.tenant_imap_sync_service import (
    TenantImapSyncError,
    sync_tenant_imap_mailbox,
)

logger = logging.getLogger(__name__)

# One scheduler instance per application process, matching the existing
# DigiCRM worker pattern. max_instances prevents overlapping batches in this
# process; each tenant's sync-state row is also locked by the sync service.
scheduler = BackgroundScheduler(timezone="UTC")
SYNC_INTERVAL_MINUTES = 5
TENANT_BATCH_LIMIT = 100


def sync_enabled_tenant_mailboxes() -> dict[str, int]:
    """Run one bounded sync pass for every verified, enabled tenant IMAP inbox."""
    db: Session = SessionLocal()
    counts = {"tenants": 0, "succeeded": 0, "failed": 0, "stored": 0, "ignored": 0}

    try:
        tenant_ids = [
            row[0]
            for row in (
                db.query(TenantCommunicationIntegration.tenant_id)
                .filter(
                    TenantCommunicationIntegration.provider == "imap",
                    TenantCommunicationIntegration.is_enabled.is_(True),
                    TenantCommunicationIntegration.connection_status == "connected",
                )
                .order_by(TenantCommunicationIntegration.tenant_id.asc())
                .limit(TENANT_BATCH_LIMIT)
                .all()
            )
        ]
        # Close the discovery session before the sync service manages its own
        # commits/rollbacks for each mailbox.
        db.close()
        db = None

        counts["tenants"] = len(tenant_ids)
        for tenant_id in tenant_ids:
            tenant_db: Optional[Session] = SessionLocal()
            try:
                result = sync_tenant_imap_mailbox(tenant_db, tenant_id)
                counts["succeeded"] += 1
                counts["stored"] += int(result.get("stored", 0))
                counts["ignored"] += int(result.get("ignored", 0))
            except TenantImapSyncError as exc:
                counts["failed"] += 1
                # The sync service stores a safe error on the tenant's sync
                # state. Do not log mailbox credentials or message contents.
                logger.warning(
                    "IMAP sync failed for tenant_id=%s: %s",
                    tenant_id,
                    str(exc),
                )
            except Exception:
                counts["failed"] += 1
                logger.exception(
                    "Unexpected IMAP sync worker error for tenant_id=%s",
                    tenant_id,
                )
            finally:
                if tenant_db is not None:
                    tenant_db.close()

        if counts["tenants"]:
            logger.info(
                "Tenant IMAP sync pass complete: tenants=%s succeeded=%s failed=%s stored=%s ignored=%s",
                counts["tenants"],
                counts["succeeded"],
                counts["failed"],
                counts["stored"],
                counts["ignored"],
            )
        return counts

    except Exception:
        logger.exception("Could not enumerate tenant IMAP integrations")
        return counts
    finally:
        if db is not None:
            db.close()


def start_tenant_email_sync_worker() -> None:
    """Start the periodic tenant IMAP synchronization job idempotently."""
    if scheduler.running:
        return

    scheduler.add_job(
        sync_enabled_tenant_mailboxes,
        "interval",
        minutes=SYNC_INTERVAL_MINUTES,
        id="tenant_imap_email_sync",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=120,
    )
    scheduler.start()
    logger.info(
        "Tenant IMAP email sync worker started (interval=%s minutes)",
        SYNC_INTERVAL_MINUTES,
    )


def stop_tenant_email_sync_worker() -> None:
    """Stop the periodic worker cleanly during application shutdown."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Tenant IMAP email sync worker stopped")
