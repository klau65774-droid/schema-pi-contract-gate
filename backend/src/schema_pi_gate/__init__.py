"""Hardened CPU-local schema contract gate for Raspberry Pi 4B embedded AI workflows."""

from .admission import StrictJsonAdmissionError, admit_json_payload
from .api import create_app
from .engine import HardenedContractEngine
from .guards import PiResourceGuard, ResourceBudgetError
from .redactor import SecretRedactor
from .storage import WalAuditStore

__version__ = "1.0.0"


__all__ = [
    "__version__",
    "HardenedContractEngine",
    "PiResourceGuard",
    "ResourceBudgetError",
    "SecretRedactor",
    "StrictJsonAdmissionError",
    "WalAuditStore",
    "admit_json_payload",
    "create_app",
]
