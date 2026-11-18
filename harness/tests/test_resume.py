"""history_for_resume with tool-calling histories (no environment needed). AI-written (Claude Code)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import actions  # noqa: E402


def test_resume_after_submit_answers_a_pending_tool_call():
    # Real (tool-calling) models submit via a tool call; the exit marker replaced its result.
    # Resuming must answer that call with a tool result, or the API rejects the request.
    nudge = "keep going"
    call = {"role": "assistant", "content": "done", "tool_calls": [{"id": "toolu_1", "type": "function",
            "function": {"name": "bash", "arguments": "{\"command\": \"echo SUBMIT\"}"}}]}
    msgs = [{"role": "user", "content": "task"}, call, {"role": "exit", "content": "", "extra": {}}]
    out = actions.history_for_resume(msgs, nudge)
    assert out[:2] == msgs[:2]
    assert out[2:] == [{"role": "tool", "tool_call_id": "toolu_1", "content": nudge}]
    assert msgs[-1]["role"] == "exit"                         # input not mutated
    # text-only (fake model) histories keep the user-message nudge
    plain = [{"role": "user", "content": "task"}, {"role": "assistant", "content": "done"}, msgs[-1]]
    assert actions.history_for_resume(plain, nudge)[-1] == {"role": "user", "content": nudge}
    assert actions.history_for_resume(msgs[:2], nudge) == msgs[:2]   # no exit marker: unchanged
