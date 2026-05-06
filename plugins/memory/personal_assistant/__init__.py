"""Personal Assistant memory plugin - bilingual user profile storage."""

from .provider import PersonalAssistantProvider
from .cli import register_cli


def register(ctx) -> None:
    """Register this plugin as a memory provider and CLI commands.

    Args:
        ctx: Plugin context with register_memory_provider and register_cli_command methods.
    """
    ctx.register_memory_provider(PersonalAssistantProvider())
    ctx.register_cli_command(
        name="memory",
        help="Personal Assistant memory (list, add, remove, stats, suggest)",
        setup_fn=_setup_memory_cli,
        handler_fn=_handle_memory_command,
        description="Manage your Personal Assistant memory",
    )


def _setup_memory_cli(subparsers):
    """Setup memory CLI subcommands."""
    from .cli import _setup_memory_cli as setup
    setup(subparsers)


def _handle_memory_command(args):
    """Handle memory CLI command."""
    from .cli import _handle_memory_command as handle
    handle(args)
