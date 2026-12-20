from __future__ import annotations

from app.modules.contacts.contracts import (
    ContactCallOutcomeUpdate,
    ContactRecord,
    CSVImportJsonRequest,
    CSVImportResponse,
)
from app.modules.contacts.domain.csv_parser import parse_contacts_csv
from app.modules.contacts.repo import ContactsRepository
from app.modules.contacts.router import router
from app.modules.contacts.service import ContactsService

__all__ = [
    "ContactRecord",
    "CSVImportJsonRequest",
    "CSVImportResponse",
    "ContactCallOutcomeUpdate",
    "parse_contacts_csv",
    "ContactsRepository",
    "ContactsService",
    "router",
]
