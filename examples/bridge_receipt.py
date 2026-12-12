"""TEST EXAMPLE ONLY. Prints a receipt without invoking any external agent.

Use in local tests to exercise the bridge contract. Never configure it as the
production dots/Astra/Codex/DeepSeek adapter or use it to claim a real review.
"""
import json
import sys

message = json.load(sys.stdin)
receipt = {
    "message_id": message["message_id"],
    "status": "accepted",
    "external_id": "example-simulation-only",
}
if message["target_role"] == "astra_review" or (message["target_role"] == "codex" and message["kind"] == "task.request"):
    # This is deliberately a synthetic echo, never execution evidence.
    receipt.update({key: message["payload"][key] for key in
                    ("model", "reasoning_mode", "reasoning_effort") if key in message["payload"]})
print(json.dumps(receipt))
