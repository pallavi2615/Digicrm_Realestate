"""
Background worker to sync BharatEVerify wallet balance.
"""

import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler

from app.db.database import SessionLocal
from app.models.system_setting import SystemSettings
from app.services.bharat_verify_client import bharat_verify_client

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


# def check_bharat_verify_balance():
#     try:
#         balance = bharat_verify_client.get_wallet_balance()

#         db = SessionLocal()
#         try:
#             settings = db.query(SystemSettings).first()
#             if not settings:
#                 settings = SystemSettings(id=1)
#                 db.add(settings)

#             settings.bharat_verify_balance = balance
#             settings.bharat_verify_last_synced_at = datetime.utcnow()

#             if balance < 5000:
#                 logger.warning(f"⚠️ BharatEVerify balance LOW: ₹{balance}")

#             db.commit()
#             logger.info(f"✅ BharatEVerify balance synced: ₹{balance}")
#         finally:
#             db.close()
#     except Exception as e:
#         logger.exception("BharatEVerify balance check failed: %s", e)

def check_bharat_verify_balance():
    # API call karo
    result = bharat_verify_client.get_wallet_balance()
    
    # Check karo ki API successful thi ya nahi
    if not result.get("success"):
        print(f"⚠️ Could not fetch balance: {result.get('message')}")
        return
    
    # Ab balance ko nikaalo
    balance = float(result.get("balance", 0.0))
    
    # Low balance check
    if balance < 5000:
        print(f"⚠️ BharatEVerify balance LOW: ₹{balance}")
        
def start_bharat_verify_monitor():
    scheduler.add_job(
        check_bharat_verify_balance,
        "interval",
        minutes=30,
        id="bharat_verify_balance_check",
        replace_existing=True,
        next_run_time=datetime.now(),   # run once immediately
    )
    scheduler.start()
    logger.info("✅ BharatEVerify monitor started")


def stop_bharat_verify_monitor():
    try:
        scheduler.shutdown()
    except Exception:
        pass