# app/models/currency.py
from sqlalchemy import Column, String, Boolean, Integer
from app.db.database import Base


class Currency(Base):
    __tablename__ = "currencies"

    code = Column(String(3), primary_key=True)          # "GBP", "USD", "INR"
    name = Column(String(100), nullable=False)           # "British Pound"
    symbol = Column(String(10))                          # "£"
    decimal_places = Column(Integer, default=2)
    is_active = Column(Boolean, default=True)