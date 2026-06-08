import unittest

from tool_call_replay_harness.assertions import (
    check_budget,
    check_contracts,
    check_counts,
    check_error_recovery,
    check_errors,
    check_forbidden_tools,
    check_order,
    check_required_tools,
    check_retries,
)
from tool_call_replay_harness.models import ToolCall


def call(tool, **kwargs):
    data = {"id": kwargs.pop("id", tool), "tool": tool, "index": kwargs.pop("index", 0)}
    data.update(kwargs)
    return ToolCall(**data)


class AssertionTests(unittest.TestCase):
    def test_order_exact_passes(self):
        self.assertEqual(check_order([call("a"), call("b")], {"sequence": ["a", "b"], "mode": "exact"}), [])

    def test_order_exact_fails(self):
        self.assertEqual(check_order([call("b"), call("a")], {"sequence": ["a", "b"], "mode": "exact"})[0].code, "order.exact")

    def test_order_prefix_fails(self):
        self.assertEqual(check_order([call("b"), call("a")], {"sequence": ["a"], "mode": "prefix"})[0].code, "order.prefix")

    def test_order_contains_passes_with_gap(self):
        self.assertEqual(check_order([call("a"), call("x"), call("b")], ["a", "b"]), [])

    def test_order_contains_fails(self):
        self.assertEqual(check_order([call("a")], ["a", "b"])[0].code, "order.contains")

    def test_order_bad_config(self):
        self.assertEqual(check_order([call("a")], {"sequence": "a"})[0].code, "config.order")

    def test_required_tool(self):
        self.assertEqual(check_required_tools([call("a")], ["b"])[0].code, "tool.required")

    def test_forbidden_tool(self):
        self.assertEqual(check_forbidden_tools([call("a")], ["a"])[0].code, "tool.forbidden")

    def test_counts_eq_passes(self):
        self.assertEqual(check_counts([call("a"), call("a")], {"a": 2}), [])

    def test_counts_max_fails(self):
        self.assertEqual(check_counts([call("a"), call("a")], {"a": {"max": 1}})[0].code, "count.max")

    def test_counts_min_fails(self):
        self.assertEqual(check_counts([call("a")], {"a": {"min": 2}})[0].code, "count.min")

    def test_retries_max_attempts(self):
        self.assertEqual(check_retries([call("a", attempt=4)], {"max_attempts": 3})[0].code, "retry.max_attempts")

    def test_retries_after_error_success(self):
        calls = [call("a", error="timeout", index=0), call("a", id="a2", attempt=2, index=1)]
        self.assertEqual(check_retries(calls, {"require_retry_after_error": True}), [])

    def test_retries_after_error_missing(self):
        calls = [call("a", error="timeout", index=0)]
        self.assertEqual(check_retries(calls, {"require_retry_after_error": True})[0].code, "retry.after_error")

    def test_errors_disallowed(self):
        self.assertEqual(check_errors([call("a", error="bad")], {"allow": False})[0].code, "error.disallowed")

    def test_errors_max(self):
        calls = [call("a", error="bad"), call("b", error="bad")]
        self.assertEqual(check_errors(calls, {"max": 1})[0].code, "error.max")

    def test_error_recovery_passes(self):
        calls = [call("a", error="bad", index=0), call("recover", index=1)]
        self.assertEqual(check_error_recovery(calls, {"within_calls": 1, "tool": "recover"}), [])

    def test_error_recovery_fails(self):
        calls = [call("a", error="bad", index=0), call("other", index=1)]
        self.assertEqual(check_error_recovery(calls, {"within_calls": 1, "tool": "recover"})[0].code, "error.recovery")

    def test_budget_max_calls(self):
        self.assertEqual(check_budget([call("a"), call("b")], {"max_calls": 1})[0].code, "budget.max_calls")

    def test_budget_max_duration(self):
        self.assertEqual(check_budget([call("a", duration_ms=10)], {"max_duration_ms": 5})[0].code, "budget.max_duration_ms")

    def test_budget_per_tool_calls(self):
        self.assertEqual(check_budget([call("a"), call("a")], {"per_tool": {"a": {"max_calls": 1}}})[0].code, "budget.per_tool.max_calls")

    def test_budget_per_tool_duration(self):
        self.assertEqual(check_budget([call("a", duration_ms=10)], {"per_tool": {"a": {"max_duration_ms": 1}}})[0].code, "budget.per_tool.max_duration_ms")

    def test_contract_required_tool(self):
        self.assertEqual(check_contracts([], [{"tool": "a", "required": True}])[0].code, "contract.required")

    def test_contract_input_required(self):
        self.assertEqual(check_contracts([call("a", input={})], [{"tool": "a", "input_required": ["x"]}])[0].code, "contract.input_required")

    def test_contract_input_equals(self):
        self.assertEqual(check_contracts([call("a", input={"x": 2})], [{"tool": "a", "input_equals": {"x": 1}}])[0].code, "contract.input_equals")

    def test_contract_input_type_passes(self):
        self.assertEqual(check_contracts([call("a", input={"x": "s"})], [{"tool": "a", "input_types": {"x": "string"}}]), [])

    def test_contract_input_type_fails(self):
        self.assertEqual(check_contracts([call("a", input={"x": 1})], [{"tool": "a", "input_types": {"x": "string"}}])[0].code, "contract.input_type")

    def test_contract_output_required(self):
        self.assertEqual(check_contracts([call("a", output={})], [{"tool": "a", "output_required": ["x"]}])[0].code, "contract.output_required")

    def test_contract_output_equals(self):
        self.assertEqual(check_contracts([call("a", output={"x": 2})], [{"tool": "a", "output_equals": {"x": 1}}])[0].code, "contract.output_equals")

    def test_contract_output_type(self):
        self.assertEqual(check_contracts([call("a", output={"x": 1})], [{"tool": "a", "output_types": {"x": "string"}}])[0].code, "contract.output_type")

    def test_contract_contains(self):
        c = call("a", input={"x": {"y": 1}}, output={"items": [{"id": 2}]})
        self.assertEqual(check_contracts([c], [{"tool": "a", "input_contains": {"x": {"y": 1}}, "output_contains": {"items": [{"id": 2}]}}]), [])


if __name__ == "__main__":
    unittest.main()
