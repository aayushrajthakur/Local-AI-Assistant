import json
import urllib.error
import urllib.request


def check_ollama(url, model):
    request = urllib.request.Request(f"{url.rstrip('/')}/api/tags")
    with urllib.request.urlopen(request, timeout=5) as response:
        data = json.loads(response.read().decode("utf-8"))
    models = [item["name"] for item in data.get("models", [])]
    return model in models, models


def _open_chat(url, model, messages, force_cpu, tools):
    body = {
        "model": model,
        "stream": True,
        "think": False,
        "messages": messages,
        "options": {"num_predict": 512},
    }
    if tools:
        body["tools"] = tools
    if force_cpu:
        body["options"]["num_gpu"] = 0
    request = urllib.request.Request(
        f"{url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return urllib.request.urlopen(request, timeout=180)


def _stream_round(url, model, messages, events, cancelled, tools):
    try:
        response = _open_chat(url, model, messages, force_cpu=False, tools=tools)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        if "CUDA error" not in detail and "llama-server process has terminated" not in detail:
            raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        events.put(("gpu_retry", None))
        response = _open_chat(url, model, messages, force_cpu=True, tools=tools)

    answer_parts = []
    tool_calls = {}
    with response:
        for raw_line in response:
            if cancelled.is_set():
                break
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            try:
                part = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError("Ollama returned an invalid streaming response.") from exc
            if part.get("error"):
                raise RuntimeError(part["error"])
            message = part.get("message", {})
            text = message.get("content", "")
            if text:
                answer_parts.append(text)
                events.put(("token", text))
            for index, tool_call in enumerate(message.get("tool_calls", [])):
                call_index = tool_call.get("index", index)
                current = tool_calls.setdefault(
                    call_index,
                    {
                        "id": tool_call.get("id", f"call_{call_index}"),
                        "type": "function",
                        "function": {"name": "", "arguments": {}},
                    },
                )
                function = tool_call.get("function", {})
                if function.get("name"):
                    current["function"]["name"] = function["name"]
                arguments = function.get("arguments", {})
                if isinstance(arguments, dict):
                    current["function"]["arguments"].update(arguments)
                elif isinstance(arguments, str):
                    previous = current["function"]["arguments"]
                    current["function"]["arguments"] = (
                        previous + arguments if isinstance(previous, str) else arguments
                    )
            if part.get("done"):
                break
    return "".join(answer_parts), list(tool_calls.values())


def stream_chat(url, model, messages, events, cancelled, tools=None, tool_host=None):
    conversation = list(messages)
    available_tools = tools or []
    for _ in range(5):
        answer, tool_calls = _stream_round(
            url, model, conversation, events, cancelled, available_tools
        )
        if cancelled.is_set():
            return answer
        if not tool_calls:
            return answer
        if not tool_host:
            raise RuntimeError("Ollama requested a tool, but the MCP host is unavailable.")

        events.put(("clear_stream", None))
        conversation.append(
            {
                "role": "assistant",
                "content": answer,
                "tool_calls": tool_calls,
            }
        )
        for tool_call in tool_calls:
            function = tool_call["function"]
            name = function.get("name", "")
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"Ollama sent invalid arguments for {name!r}.") from exc
            events.put(("tool_status", name))
            try:
                result = tool_host.call_tool(name, arguments)
            except Exception as exc:
                result = f"Tool error: {exc}"
                events.put(("tool_error", f"{name}: {exc}"))
                if name == "search_images":
                    events.put(("image_search_error", str(exc)))
            else:
                if name == "get_top_news":
                    events.put(("direct_tool_result", result))
                    return ""
                if name in {"show_map", "show_map_at_current_location"}:
                    events.put(("chat_map_result", result))
                    return ""
                if name == "search_images":
                    events.put(("image_search_results", result))
            conversation.append(
                {
                    "role": "tool",
                    "tool_name": name,
                    "content": result,
                }
            )
    raise RuntimeError("The assistant exceeded the MCP tool-call limit.")
