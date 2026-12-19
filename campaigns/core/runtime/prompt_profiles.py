"""Backward-compatible runtime import for the core prompt-profile resolver."""

from campaigns.core.prompt_profile_loader import ResolvedPromptProfile, load_prompt_profile

__all__ = ["ResolvedPromptProfile", "load_prompt_profile"]
