from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    # Bind all C03 ORM tables to the C03-owned readiness schema.
    metadata = MetaData(schema="readiness")
