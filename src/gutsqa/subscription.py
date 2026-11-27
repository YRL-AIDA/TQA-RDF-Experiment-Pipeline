"""Use the signed-in Codex CLI as a stateless text transport."""
import json
import subprocess
import tempfile


def chat(config, messages, tools):
    request = {
        "instruction": "Continue this table QA trajectory. Use only the listed table tools. "
        "Return a single JSON object. To request a tool, return tool (name) and arguments (object). "
        "For the final response return answer and explanation. Do not use native Codex tools.",
        "messages": messages,
        "tools": tools,
    }
    with tempfile.TemporaryDirectory() as folder:
        command = [
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--disable", "shell_tool", "--disable", "apps",
            "--disable", "plugins", "--disable", "hooks", "--enable", "skip_host_skill_discovery",
            "-c", 'web_search="disabled"', "-s", "read-only", "-m", config["model"],
            "-C", folder, "--json", "-",
        ]
        result = subprocess.run(command, input=json.dumps(request), capture_output=True,
                                encoding="utf-8", errors="replace", cwd=folder,
                                timeout=config.get("timeout_seconds", 120), check=True)
    events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    items = [e["item"] for e in events if e.get("type") == "item.completed"]
    if any(i["type"] not in {"agent_message", "reasoning", "error"} for i in items):
        raise ValueError(f"Unexpected CLI event types: {[i['type'] for i in items]}")
    raw = next(i["text"] for i in reversed(items) if i["type"] == "agent_message")
    obj = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    message = {"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)}
    if "tool" in obj:
        message.update(content=None, tool_calls=[{"id": f"call-{len(messages)}", "type": "function",
                       "function": {"name": obj["tool"], "arguments": json.dumps(obj["arguments"])}}])
    usage = next(e["usage"] for e in events if e.get("type") == "turn.completed")
    prompt, completion = usage["input_tokens"], usage["output_tokens"]
    return {"choices": [{"message": message}], "usage": {"prompt_tokens": prompt,
            "completion_tokens": completion, "total_tokens": prompt + completion}}
