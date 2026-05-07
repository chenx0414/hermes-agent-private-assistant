"""Personal Assistant memory plugin - bilingual user profile storage."""

from .provider import PersonalAssistantProvider


def register(ctx) -> None:
    """Register this plugin as a memory provider and CLI commands.

    Args:
        ctx: Plugin context with register_memory_provider and register_cli_command methods.
    """
    ctx.register_memory_provider(PersonalAssistantProvider())
    from .cli import personal_assistant_command, register_cli

    ctx.register_cli_command(
        name="personal_assistant",
        help="Personal Assistant memory (list, add, remove, stats, suggest)",
        setup_fn=register_cli,
        handler_fn=personal_assistant_command,
        description="Manage your Personal Assistant memory",
    )
