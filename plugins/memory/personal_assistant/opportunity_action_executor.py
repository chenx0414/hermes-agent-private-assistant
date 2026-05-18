"""OpportunityActionExecutor - Executes opportunity actions.

Per spec section 10: Executes OpportunityAction and returns ExecutionResult.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from .opportunity_action_adapters import (
    AdapterExecutionResult,
    OpportunityActionAdapterRegistry,
)
from .opportunity_actions import OpportunityAction, OpportunityActionExecutionResult


class AutomationAdapter(Protocol):
    """Protocol for automation adapters per spec section 16.2."""

    @property
    def capability(self) -> str:
        """The capability this adapter provides."""
        ...

    def is_available(self) -> bool:
        """Check if the adapter is available."""
        ...

    def create_recurring(
        self,
        *,
        title: str,
        prompt: str,
        schedule_hint: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        """Create a recurring automation."""
        ...


class NoopAutomationAdapter:
    """Noop adapter that reports unavailable per spec section 16.3.

    This is the default adapter for MVP.
    """

    @property
    def capability(self) -> str:
        return "automation.create"

    def is_available(self) -> bool:
        return False

    def create_recurring(
        self,
        *,
        title: str,
        prompt: str,
        schedule_hint: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        return {
            "success": False,
            "error": "adapter_not_available",
        }


class FakeAutomationAdapter:
    """Fake adapter for testing per spec section 16.3.

    Always available and returns success.
    """

    @property
    def capability(self) -> str:
        return "automation.create"

    def is_available(self) -> bool:
        return True

    def create_recurring(
        self,
        *,
        title: str,
        prompt: str,
        schedule_hint: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        return {
            "success": True,
            "automation_id": "fake-123",
            "title": title,
            "prompt": prompt,
            "schedule_hint": dict(schedule_hint),
        }


# MVP allowed execution modes per spec section 7.4
ALLOWED_EXECUTION_MODES = frozenset({
    "explain_only",
    "local_plan",
    "memory_write",
    "automation_create",
})

# Blocked execution modes per spec section 7.4
BLOCKED_EXECUTION_MODES = frozenset({
    "external_tool",
})


class OpportunityActionExecutor:
    """Executes opportunity actions.

    Per spec section 10: Responsible for:
    - Validating action status
    - Checking capabilities
    - Routing to appropriate execution strategy
    - Updating action and opportunity status
    """

    def __init__(
        self,
        automation_adapter: AutomationAdapter | None = None,
        adapter_registry: OpportunityActionAdapterRegistry | None = None,
    ) -> None:
        """Initialize executor with optional adapter and/or registry.

        Per spec section 7.3: when adapter_registry is provided, it takes
        priority over the legacy automation_adapter parameter.

        Args:
            automation_adapter: Legacy single-adapter parameter (optional).
            adapter_registry: Registry of adapters by capability (optional).
        """
        self._automation_adapter = automation_adapter or NoopAutomationAdapter()
        self._adapter_registry = adapter_registry

    def execute(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute an opportunity action.

        Per spec section 10.1: validates status and routes to strategy.

        Args:
            action: The action to execute
            repo: The repository for status updates

        Returns:
            OpportunityActionExecutionResult
        """
        # Per spec section 10.1: validate action status
        if action.status != "confirmed":
            return self._blocked_result(
                action,
                repo,
                error_code="action_not_confirmed",
                message="Action must be confirmed before execution",
            )

        # Mark as running
        repo.mark_running(action.id)

        # Route to execution strategy based on execution_mode
        if action.execution_mode == "explain_only":
            return self._execute_explain_only(action, repo)
        elif action.execution_mode == "local_plan":
            return self._execute_local_plan(action, repo)
        elif action.execution_mode == "memory_write":
            return self._execute_memory_write(action, repo)
        elif action.execution_mode == "automation_create":
            return self._execute_automation_create(action, repo)
        elif action.execution_mode == "external_tool":
            return self._execute_external_tool(action, repo)
        else:
            return self._blocked_result(
                action,
                repo,
                error_code="unknown_execution_mode",
                message=f"Unknown execution mode: {action.execution_mode}",
            )

    def _execute_explain_only(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute explain_only mode.

        Per spec section 10.2:
        - No tool calls
        - action.status = completed
        - opportunity.status = accepted
        """
        # Build message about missing capabilities
        if action.missing_capabilities:
            caps_str = "、".join(action.missing_capabilities)
            message = f"当前需要配置 {caps_str}。"
        else:
            message = "已完成说明。"

        # Mark action completed
        repo.mark_completed(action.id, result={
            "explanation_provided": True,
            "missing_capabilities": list(action.missing_capabilities),
        })

        return OpportunityActionExecutionResult(
            success=True,
            status="completed",
            message=message,
            action_id=action.id,
            opportunity_id=action.opportunity_id,
            result={"explanation_provided": True},
        )

    def _execute_local_plan(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute local_plan mode.

        Per spec section 10.2:
        - Write plan to result_json
        - action.status = completed
        - opportunity.status = accepted
        """
        # Extract question from arguments
        question = action.arguments.get("question", "")
        plan_type = action.arguments.get("followup_options", [{}])[0] if action.arguments.get("followup_options") else "general"

        result_data = {
            "plan_created": True,
            "plan_type": plan_type,
            "question": question,
            "action_type": action.action_type,
        }

        # Mark action completed
        repo.mark_completed(action.id, result=result_data)

        return OpportunityActionExecutionResult(
            success=True,
            status="completed",
            message=f"已创建计划: {question}",
            action_id=action.id,
            opportunity_id=action.opportunity_id,
            result=result_data,
        )

    def _execute_memory_write(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute memory_write mode.

        Per spec section 10.2:
        - Write to personal_assistant local memory
        - Must have confirmation
        """
        # For MVP, treat as local_plan
        return self._execute_local_plan(action, repo)

    def _execute_automation_create(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute automation_create mode.

        Per spec section 7.3:
        - Check adapter_registry first for "automation.create" adapter
        - Fall back to legacy self._automation_adapter
        - If missing/unavailable: action.status = needs_setup
        - If available: call adapter.execute(), map result to status
        """
        # Find adapter: registry first, then legacy
        adapter = None
        if self._adapter_registry is not None:
            adapter = self._adapter_registry.get("automation.create")

        if adapter is None:
            # Use legacy adapter interface
            return self._execute_automation_create_legacy(action, repo)

        # Use registry adapter (OpportunityActionAdapter protocol)
        if not adapter.is_available():
            repo.mark_needs_setup(
                action.id,
                missing_capabilities=["automation.create"],
                result={"message": "automation.create capability not available"},
            )
            return OpportunityActionExecutionResult(
                success=False,
                status="needs_setup",
                message="当前缺少 automation.create，暂时不能直接创建自动化。",
                action_id=action.id,
                opportunity_id=action.opportunity_id,
                missing_capabilities=("automation.create",),
                result={"message": "automation.create capability not available"},
            )

        try:
            result = adapter.execute(action)

            if result.success:
                repo.mark_completed(action.id, result=dict(result.result))
                return OpportunityActionExecutionResult(
                    success=True,
                    status="completed",
                    message=result.message,
                    action_id=action.id,
                    opportunity_id=action.opportunity_id,
                    result=dict(result.result),
                )
            elif result.status == "blocked":
                repo.mark_blocked(
                    action.id,
                    error=dict(result.error) if result.error else {"code": "adapter_blocked"},
                )
                return OpportunityActionExecutionResult(
                    success=False,
                    status="blocked",
                    message=result.message,
                    action_id=action.id,
                    opportunity_id=action.opportunity_id,
                    error=dict(result.error) if result.error else {"code": "adapter_blocked"},
                )
            else:
                repo.mark_failed(
                    action.id,
                    error=dict(result.error) if result.error else {"code": "adapter_failed"},
                )
                return OpportunityActionExecutionResult(
                    success=False,
                    status="failed",
                    message=result.message,
                    action_id=action.id,
                    opportunity_id=action.opportunity_id,
                    error=dict(result.error) if result.error else {"code": "adapter_failed"},
                )

        except Exception as e:
            repo.mark_failed(
                action.id,
                error={"code": "adapter_exception", "message": str(e)},
            )
            return OpportunityActionExecutionResult(
                success=False,
                status="failed",
                message=f"执行失败: {str(e)}",
                action_id=action.id,
                opportunity_id=action.opportunity_id,
                error={"code": "adapter_exception", "message": str(e)},
            )

    def _execute_automation_create_legacy(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute automation_create using legacy AutomationAdapter protocol."""
        if not self._automation_adapter.is_available():
            repo.mark_needs_setup(
                action.id,
                missing_capabilities=["automation.create"],
                result={"message": "automation.create capability not available"},
            )
            return OpportunityActionExecutionResult(
                success=False,
                status="needs_setup",
                message="当前缺少 automation.create，暂时不能直接创建自动化。",
                action_id=action.id,
                opportunity_id=action.opportunity_id,
                missing_capabilities=("automation.create",),
                result={"message": "automation.create capability not available"},
            )

        try:
            adapter_result = self._automation_adapter.create_recurring(
                title=action.arguments.get("title", action.title),
                prompt=action.arguments.get("prompt", action.description),
                schedule_hint=action.arguments.get("schedule_hint", {}),
            )

            if adapter_result.get("success"):
                repo.mark_completed(action.id, result=adapter_result)
                return OpportunityActionExecutionResult(
                    success=True,
                    status="completed",
                    message="已创建自动化。",
                    action_id=action.id,
                    opportunity_id=action.opportunity_id,
                    result=adapter_result,
                )
            else:
                repo.mark_failed(
                    action.id,
                    error={
                        "code": "adapter_execution_failed",
                        "adapter": "automation",
                        "message": adapter_result.get("error", "Unknown error"),
                    },
                )
                return OpportunityActionExecutionResult(
                    success=False,
                    status="failed",
                    message=f"自动化创建失败: {adapter_result.get('error', 'Unknown')}",
                    action_id=action.id,
                    opportunity_id=action.opportunity_id,
                    error={
                        "code": "adapter_execution_failed",
                        "adapter": "automation",
                        "message": adapter_result.get("error", "Unknown error"),
                    },
                )
        except Exception as e:
            repo.mark_failed(
                action.id,
                error={"code": "adapter_exception", "adapter": "automation", "message": str(e)},
            )
            return OpportunityActionExecutionResult(
                success=False,
                status="failed",
                message=f"执行失败: {str(e)}",
                action_id=action.id,
                opportunity_id=action.opportunity_id,
                error={"code": "adapter_exception", "adapter": "automation", "message": str(e)},
            )

    def _execute_external_tool(
        self,
        action: OpportunityAction,
        repo: Any,
    ) -> OpportunityActionExecutionResult:
        """Execute external_tool mode.

        Per spec section 10.2:
        - MVP blocks all external_tool execution
        - action.status = blocked
        """
        return self._blocked_result(
            action,
            repo,
            error_code="external_tool_execution_not_supported",
            message="MVP 不支持执行该外部动作。",
        )

    def _blocked_result(
        self,
        action: OpportunityAction,
        repo: Any,
        error_code: str,
        message: str,
    ) -> OpportunityActionExecutionResult:
        """Create a blocked result."""
        repo.mark_blocked(
            action.id,
            error={"code": error_code, "message": message},
        )

        return OpportunityActionExecutionResult(
            success=False,
            status="blocked",
            message=message,
            action_id=action.id,
            opportunity_id=action.opportunity_id,
            error={"code": error_code, "message": message},
        )
