"""
LangGraph workflow for chat agent
Self-planning agent with tool orchestration using LangGraph
"""

from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END
import logging
import json
from utils.tool_catalog import TOOL_CATALOG

logger = logging.getLogger(__name__)


class ChatState(TypedDict):
    """State for the chat workflow"""

    user_message: str
    conversation_history: List[Dict[str, str]]
    response: Dict[str, Any]
    tool_calls: List[Dict[str, Any]]
    tool_results: List[Dict[str, Any]]
    graph_client: Any
    email_rag_client: Any
    profile_rag_client: Any
    llm_client: Any
    # Iterative planning fields
    llm_messages: List[Dict[str, Any]]
    iterations: int
    max_iterations: int


def build_system_prompt() -> str:
    """Build a compact base system prompt (token-light)."""
    return (
        "You are an intelligent mail assistant (Planner + Tool Orchestrator)."
        "Use as few steps as possible to accomplish the user's intent and call tools when necessary."
        "Operations with side effects (changing categories / sending emails / writing profiles) require user confirmation."
        "Answer concisely in English; list items clearly when needed."
        "Only perform profile checks and prompts when the user explicitly asks to create/init a profile or to configure preferences."
    )


def build_onboarding_hint() -> str:
    """A short, on-demand onboarding hint appended only when needed."""
    return (
        "Profile init hint: first call rag.query_profile(q:'profile-check', top_k:1) to check for an existing profile;"
        "If empty, ask step-by-step for: 1) course/research topics 2) interests/preferences 3) disinterests 4) writing tone 5) signature;"
        "After collecting, call rag.profile_write and rag.graph_upsert."
    )


def _should_include_onboarding_hint(user_text: str) -> bool:
    """Heuristic to decide whether to include onboarding hint to save tokens."""
    if not user_text:
        return False
    text = user_text.lower()
    keywords = [
        "create profile",
        "init profile",
        "initialize profile",
        "onboard",
        "setup profile",
        "configure preferences",
        # Keep English keywords for onboarding; Chinese legacy keywords removed per translation
    ]
    # also match simple English hints if any
    en_keywords = ["onboard", "onboarding", "init profile", "setup profile"]
    return any(k in user_text for k in keywords) or any(k in text for k in en_keywords)


def format_tools_for_llm() -> List[Dict[str, Any]]:
    """Format tool catalog for LLM function calling"""
    formatted_tools = []
    for tool in TOOL_CATALOG:
        formatted_tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["args_schema"],
                },
            }
        )
    return formatted_tools


def _normalize_tool_call(tc: Any) -> Dict[str, Any]:
    """Normalize provider-specific tool call objects into a plain dict.

    Supports OpenAI SDK objects like ChatCompletionMessageToolCall /
    ChatCompletionMessageFunctionToolCall as well as dicts.
    """
    # Already a dict
    if isinstance(tc, dict):
        # Ensure sub-keys exist
        fn = tc.get("function") or {}
        name = fn.get("name") if isinstance(fn, dict) else None
        args = None
        if isinstance(fn, dict):
            args = fn.get("arguments")
        # Coerce to string for safety
        return {
            "id": tc.get("id"),
            "type": tc.get("type", "function"),
            "function": {
                "name": name,
                "arguments": args if isinstance(args, str) else json.dumps(args or {}),
            },
        }

    # Object from OpenAI SDK with attributes
    try:
        # Typical attributes: .id, .type, .function.name, .function.arguments
        fn = getattr(tc, "function", None)
        name = getattr(fn, "name", None) if fn is not None else None
        args = getattr(fn, "arguments", None) if fn is not None else None
        # Some providers may wrap arguments as non-str; ensure string JSON
        if not isinstance(args, str):
            try:
                args = json.dumps(args or {})
            except Exception:
                args = "{}"
        return {
            "id": getattr(tc, "id", None),
            "type": getattr(tc, "type", "function"),
            "function": {
                "name": name,
                "arguments": args,
            },
        }
    except Exception:
        # Last resort: stringize
        return {
            "id": None,
            "type": "function",
            "function": {"name": None, "arguments": "{}"},
            "raw": str(tc),
        }


def _normalize_tool_calls(calls: Any) -> List[Dict[str, Any]]:
    try:
        return [
            _normalize_tool_call(tc) for tc in (calls or [])  # type: ignore[arg-type]
        ]
    except Exception:
        return []


def plan_node(state: ChatState) -> ChatState:
    """
    Planning node: LLM decides which tools to call
    """
    try:
        llm = state["llm_client"]
        user_message = state["user_message"]
        history = state.get("conversation_history", [])

        # Initialize iterative state if missing
        if state.get("llm_messages") is None or not state.get("llm_messages"):
            # Base compact system prompt
            state["llm_messages"] = [
                {"role": "system", "content": build_system_prompt()}
            ]
            # Append a small onboarding hint only when the user explicitly mentions it
            try:
                if _should_include_onboarding_hint(user_message):
                    state["llm_messages"].append(
                        {"role": "system", "content": build_onboarding_hint()}
                    )
            except Exception:
                pass
            if history:
                state["llm_messages"].extend(history)
            state["llm_messages"].append({"role": "user", "content": user_message})
            state.setdefault("iterations", 0)
            state.setdefault("max_iterations", 4)

        messages = state["llm_messages"]

        # Prepare tools
        tools = format_tools_for_llm()

        # Call LLM with tools
        logger.info("Calling LLM for planning")
        response = llm.call_with_tools(messages, tools, temperature=0.7)

        # Extract tool calls
        message = response["choices"][0]["message"]

        # Append assistant message to the running transcript
        state["llm_messages"].append(
            {
                "role": "assistant",
                "content": message.get("content", "") or "",
                "tool_calls": _normalize_tool_calls(message.get("tool_calls", [])),
            }
        )

        normalized_calls = _normalize_tool_calls(message.get("tool_calls", []))
        if normalized_calls:
            state["tool_calls"] = normalized_calls
        else:
            # Direct answer without tools
            state["response"] = {
                "type": "answer",
                "content": message.get("content", ""),
                "tool_calls": [],
            }

        return state
    except Exception as e:
        logger.error(f"Planning failed: {e}")
        state["response"] = {
            "type": "error",
            "error": str(e),
        }
        return state


def execute_tools_node(state: ChatState) -> ChatState:
    """
    Tool execution node: Execute planned tool calls
    """
    try:
        tool_calls = state["tool_calls"]
        if not tool_calls:
            return state

        graph = state["graph_client"]
        email_rag = state["email_rag_client"]
        profile_rag = state["profile_rag_client"]

        results = []
        logger.info(f"Executing {len(tool_calls)} planned tool calls")
        for tool_call in tool_calls:
            function_name = tool_call["function"]["name"]
            try:
                arguments = json.loads(tool_call["function"].get("arguments", "{}"))
            except Exception:
                arguments = {}

            logger.info(
                f"Tool call start: id={tool_call.get('id')} function={function_name} args={arguments}"
            )
            start_ts = None
            try:
                import time

                start_ts = time.time()
                result = execute_single_tool(
                    function_name, arguments, graph, email_rag, profile_rag
                )
                duration = round((time.time() - start_ts) * 1000)
                logger.info(
                    f"Tool call success: id={tool_call.get('id')} function={function_name} duration_ms={duration} result={str(result)[:200]}"
                )

                results.append(
                    {
                        "tool_call_id": tool_call.get("id"),
                        "function_name": function_name,
                        "result": result,
                        "success": True,
                        "duration_ms": duration,
                    }
                )

                # Append tool result message for the LLM to read in the next round
                try:
                    state.setdefault("llm_messages", []).append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.get("id"),
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )
                except Exception:
                    state.setdefault("llm_messages", []).append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.get("id"),
                            "content": str(result),
                        }
                    )
            except Exception as e:
                duration = None
                if start_ts:
                    try:
                        import time

                        duration = round((time.time() - start_ts) * 1000)
                    except Exception:
                        duration = None
                logger.error(f"Tool execution failed: {function_name} - {e}")
                results.append(
                    {
                        "tool_call_id": tool_call.get("id"),
                        "function_name": function_name,
                        "error": str(e),
                        "success": False,
                        "duration_ms": duration,
                    }
                )

        state["tool_results"] = results
        # Increment iteration counter and clear tool calls for next planning step
        state["iterations"] = state.get("iterations", 0) + 1
        state["tool_calls"] = []
        return state
    except Exception as e:
        logger.error(f"Tool execution failed: {e}")
        state["response"] = {
            "type": "error",
            "error": str(e),
        }
        return state


def execute_single_tool(
    function_name: str, arguments: Dict, graph, email_rag, profile_rag
) -> Any:
    """Execute a single tool call"""
    if function_name == "rag.query_email":
        return email_rag.query(arguments["q"], top_k=arguments.get("top_k", 5))
    elif function_name == "rag.query_profile":
        return profile_rag.query(arguments["q"], top_k=arguments.get("top_k", 5))
    elif function_name == "rag.profile_write":
        return profile_rag.insert_documents([arguments["text"]])
    elif function_name == "rag.graph_upsert":
        return profile_rag.upsert_graph(
            arguments.get("entities", []), arguments.get("relations", [])
        )
    elif function_name == "graph.delta":
        folder_id = arguments.get("folderId", "inbox")
        delta_link = arguments.get("deltaLink")
        return graph.get_messages_delta(folder_id, delta_link)
    elif function_name == "graph.get_message":
        return graph.get_message(arguments["id"], select=arguments.get("select"))
    elif function_name == "graph.patch_categories":
        return graph.patch_categories(arguments["id"], arguments["categories"])
    elif function_name == "graph.add_extension":
        return graph.add_extension(
            arguments["id"], arguments["name"], arguments["data"]
        )
    elif function_name == "graph.create_reply_and_send":
        mode = arguments.get("mode", "reply")
        body = arguments.get("body", "")
        # If mode is sendMail, use direct send API
        if mode == "sendMail":
            to = arguments.get("to", []) or []
            cc = arguments.get("cc", []) or []
            subject = arguments.get("subject", "")
            # Fallback subject if not provided
            if not subject:
                subject = "Re:"
            graph.send_mail(
                to_recipients=to, subject=subject, body=body, cc_recipients=cc
            )
            return {"status": "sent"}
        # Otherwise create a reply draft; clients can follow-up to send
        return graph.create_reply_draft(arguments["id"], comment=body)
    elif function_name == "graph.calendar_view":
        return graph.get_calendar_view(
            arguments["start"], arguments["end"], arguments.get("tz", "UTC")
        )
    elif function_name == "graph.master_categories":
        action = arguments["action"]
        if action == "list":
            return graph.list_master_categories()
        elif action == "create":
            return graph.create_master_category(
                arguments["name"], arguments.get("color", "preset0")
            )
        elif action == "delete":
            # Support deleting by single id, single name, or multiple names/names list
            deleted_count = 0
            details: List[Dict[str, Any]] = []

            def _delete_one_by_id(cid: str):
                try:
                    graph.delete_master_category(cid)
                    return {"id": cid, "deleted": 1}
                except Exception as ex:
                    return {"id": cid, "deleted": 0, "error": str(ex)}

            # If explicit id provided, delete that
            if arguments.get("id"):
                res = _delete_one_by_id(arguments.get("id"))
                details.append(res)
                deleted_count += res.get("deleted", 0)
                return {"deleted": deleted_count, "details": details}

            # Collect candidate names (support 'name' single str or list under 'name' or 'names')
            candidate_names = []
            name_field = arguments.get("name")
            if isinstance(name_field, list):
                candidate_names.extend(name_field)
            elif isinstance(name_field, str) and name_field:
                candidate_names.append(name_field)

            names_field = arguments.get("names")
            if isinstance(names_field, list):
                candidate_names.extend(names_field)

            if not candidate_names:
                raise ValueError(
                    "graph.master_categories.delete requires 'id' or 'name(s)'"
                )

            # Iterate and delete each
            for nm in candidate_names:
                try:
                    resolved = graph.find_master_category_id_by_name(nm)
                    if not resolved:
                        details.append(
                            {"name": nm, "deleted": 0, "message": "not found"}
                        )
                        continue
                    res = _delete_one_by_id(resolved)
                    if res.get("deleted"):
                        deleted_count += 1
                    # attach original name for clarity
                    res["name"] = nm
                    details.append(res)
                except Exception as ex:
                    details.append({"name": nm, "deleted": 0, "error": str(ex)})

            return {"deleted": deleted_count, "details": details}
    elif function_name == "feedback.apply":
        # Apply feedback using FeedbackAgent
        from agents.feedback_agent import FeedbackAgent

        agent = FeedbackAgent(graph, profile_rag)
        payload = {
            "message_id": arguments.get("id"),
            "categories": arguments.get("categories"),
            "priority": arguments.get("priority"),
            "need_reply": arguments.get("need_reply"),
            "recommended_actions": arguments.get("recommended_actions"),
            "like_topics": arguments.get("like_topics"),
            "dislike_topics": arguments.get("dislike_topics"),
            "note": arguments.get("note"),
        }
        return agent.apply(payload)
    else:
        raise ValueError(f"Unknown tool: {function_name}")


def respond_node(state: ChatState) -> ChatState:
    """
    Response node: Format final response
    """
    try:
        # If response already set (direct answer or error), return
        if state.get("response"):
            return state

        # Format response with tool results
        tool_calls = state.get("tool_calls", [])
        tool_results = state.get("tool_results", [])

        # Heuristic: onboarding if profile query returns empty/no references
        def _is_empty_profile(r: Dict[str, Any]) -> bool:
            if r.get("function_name") != "rag.query_profile":
                return False
            result = r.get("result") or {}
            # Common shapes: {response: "No relevant...", references: []} or {results: []}
            if result.get("references") == []:
                return True
            if not result.get("results") and (
                isinstance(result.get("response"), str)
                and "No relevant" in result.get("response")
            ):
                return True
            return False

        if any(_is_empty_profile(r) for r in tool_results):
            # Ask first onboarding question
            state["response"] = {
                "type": "answer",
                "content": (
                    "No profile record detected. Let's create your basic profile:\n"
                    "1) Please briefly describe your course(s) or research topics (comma-separated)."
                ),
                "tool_calls": tool_calls,
                "tool_results": tool_results,
            }
        else:
            # Default: return tool execution summary + a short natural language line
            ok = sum(1 for r in tool_results if r.get("success"))
            fail = len(tool_results) - ok
            summary = f"Completed {ok} tool call(s)" + (f", {fail} failed" if fail else "")
            state["response"] = {
                "type": "tool_execution",
                "content": summary,
                "tool_calls": tool_calls,
                "tool_results": tool_results,
            }

        return state
    except Exception as e:
        logger.error(f"Response formatting failed: {e}")
        state["response"] = {
            "type": "error",
            "error": str(e),
        }
        return state


def should_execute_tools(state: ChatState) -> str:
    """
    Conditional edge: Decide whether to execute tools or skip to response
    """
    if state.get("tool_calls") and not state.get("response"):
        return "execute_tools"
    else:
        return "respond"


def should_loop_or_respond(state: ChatState) -> str:
    """After executing tools, decide to loop for another planning step or respond."""
    # If response already prepared (e.g., error or onboarding prompt), finish
    if state.get("response"):
        return "respond"
    # Respect iteration cap
    max_iters = state.get("max_iterations", 4)
    iters = state.get("iterations", 0)
    if iters >= max_iters:
        return "respond"
    # Otherwise, go back to plan for next round
    return "plan"


def create_chat_workflow(graph_client, email_rag, profile_rag, llm):
    """
    Create the LangGraph workflow for chat

    Workflow: Plan -> (Execute Tools) -> Respond
    """
    # Create workflow
    workflow = StateGraph(ChatState)

    # Add nodes
    workflow.add_node("plan", plan_node)
    workflow.add_node("execute_tools", execute_tools_node)
    workflow.add_node("respond", respond_node)

    # Add edges
    workflow.set_entry_point("plan")
    workflow.add_conditional_edges(
        "plan",
        should_execute_tools,
        {"execute_tools": "execute_tools", "respond": "respond"},
    )
    workflow.add_conditional_edges(
        "execute_tools",
        should_loop_or_respond,
        {"plan": "plan", "respond": "respond"},
    )
    workflow.add_edge("respond", END)

    # Compile workflow
    return workflow.compile()
