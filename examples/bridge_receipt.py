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
if message["target_role"] == "astra_review":
    receipt["model"] = "gpt-6.2-astra"
    receipt["reasoning_effort"] = "max"
print(json.dumps(receipt))
