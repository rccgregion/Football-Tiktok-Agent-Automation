"""Agent B — Verification (the hard gate)."""
from .agent import VerificationAgent
from .corrections import CorrectionsStore, prompt_block
from .prompts import SYSTEM_PROMPT as VERIFICATION_SYSTEM_PROMPT
from .signing import sign_fact_sheet, verify_fact_sheet
from .structured_checks import Decision, StructuredChecks

__all__ = [
    "VerificationAgent", "StructuredChecks", "Decision",
    "CorrectionsStore", "prompt_block",
    "sign_fact_sheet", "verify_fact_sheet", "VERIFICATION_SYSTEM_PROMPT",
]
