"""recon: data contracts and record level reconciliation for pipeline migrations."""

from .compare import ReconResult, reconcile
from .contract import Contract, ContractError, ValidationResult, validate
from .evolution import check_version, diff

__version__ = "0.1.0"
__all__ = ["Contract", "ContractError", "ReconResult", "ValidationResult", "check_version",
           "diff", "reconcile", "validate", "__version__"]
