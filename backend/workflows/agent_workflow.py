"""
LangGraph workflow for email processing
Orchestrates Ingestion, Classifier, and Persister agents
"""

from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END
import logging

logger = logging.getLogger(__name__)


class AgentState(TypedDict):
    """State for the agent workflow"""

    messages: List[Dict[str, Any]]  # Raw messages from Graph API
    ingestion_agent: Any  # Ingestion agent instance
    classifier_agent: Any  # Classifier agent instance
    persister_agent: Any  # Persister agent instance
    classified_emails: List[Dict[str, Any]]  # Classified results
    errors: List[str]  # Error messages
    events: List[Dict[str, Any]]  # Progress events for UI
    force_reprocess: bool  # Force bypass of extension-based skip logic
    rag_pending: bool  # Whether RAG indexing is pending for this batch


def ingest_node(state: AgentState) -> AgentState:
    """
    Ingestion node: standardize and insert emails into EmailRAG
    """
    try:
        import time

        messages = state["messages"]
        ingestion_agent = state["ingestion_agent"]
        persister_agent = state["persister_agent"]

        count = len(messages)
        logger.info(f"[workflow] ingest_start count={count}")
        t0 = time.time()
        state.setdefault("events", []).append(
            {
                "step": "ingest_start",
                "message": f"Starting ingestion of {count} messages into EmailRAG",
                "count": count,
            }
        )

        # Filter out messages already marked as ingested via open extension (unless forced)
        force = bool(state.get("force_reprocess"))
        logger.info(f"[workflow] ingest_force={force}")
        to_ingest: List[Dict[str, Any]] = []
        skipped_ingested = 0
        if force:
            to_ingest = list(messages)
        else:
            for msg in messages:
                mid = msg.get("id")
                try:
                    ext = (
                        persister_agent.graph.get_extension(mid, "ai.mail.meta")
                        if mid
                        else None
                    )
                    if ext and (ext.get("rag_inserted") or ext.get("rag_track_id")):
                        skipped_ingested += 1
                        continue
                except Exception:
                    # On error, do not assume ingested; proceed to ingest to avoid data loss
                    pass
                to_ingest.append(msg)

        logger.info(
            f"[workflow] ingest_filter to_ingest={len(to_ingest)} skipped_already_ingested={skipped_ingested}"
        )

        # Ingest messages into EmailRAG (only for those not already ingested)
        track_ids: List[str] = []
        if to_ingest:
            track_ids = ingestion_agent.ingest_messages(to_ingest)
        if track_ids:
            state["events"].append(
                {
                    "step": "ingest_enqueue",
                    "message": "EmailRAG async indexing enqueued",
                    "track_ids": track_ids,
                }
            )
            # Mark that RAG indexing is pending; classifier can skip EmailRAG context this round
            state["rag_pending"] = True

        # Standardize messages for classification
        standardized = [ingestion_agent.standardize_message(msg) for msg in messages]

        # Optional: Enrich profile for important/flagged emails (best-effort)
        # Simplified as per request: ONLY enrich for emails that are newly ingested in this run (to_ingest)
        try:
            enriched = 0
            new_ids = {m.get("id") for m in to_ingest if m.get("id")}
            for sm in standardized:
                try:
                    # Skip emails that were already ingested previously
                    if sm.get("id") not in new_ids:
                        continue
                    imp = str(sm.get("importance", "")).lower()
                    flag = str(sm.get("flag_status", "")).lower()
                    # Only enrich profile for important/flagged emails, and only on first ingestion
                    if flag == "flagged" or imp == "high":
                        res = ingestion_agent.analyze_and_update_profile(sm)  # type: ignore[attr-defined]
                        if res and res.get("inserted"):
                            enriched += 1
                except Exception:
                    # never block ingest on enrichment errors
                    pass
            if enriched:
                state.setdefault("events", []).append(
                    {
                        "step": "profile_enrich",
                        "message": f"Profile updated with {enriched} items from important/flagged emails",
                        "count": enriched,
                    }
                )
        except Exception:
            # Swallow any unexpected errors from enrichment phase
            pass

        # Update state with standardized messages
        state["messages"] = standardized

        duration_ms = int((time.time() - t0) * 1000)
        state["events"].append(
            {
                "step": "ingest_done",
                "message": f"Ingestion complete, standardized {count} messages ({duration_ms} ms), skipped already ingested {skipped_ingested}",
                "count": count,
                "duration_ms": duration_ms,
            }
        )

        # Mark ingested on those actually enqueued (best-effort)
        if to_ingest:
            for msg in to_ingest:
                mid = msg.get("id")
                if mid:
                    try:
                        persister_agent.mark_ingested(
                            mid, track_ids[0] if track_ids else None
                        )
                    except Exception:
                        pass
        return state
    except Exception as e:
        logger.error(f"[workflow] ingest_failed: {e}")
        state["errors"].append(f"Ingestion error: {str(e)}")
        return state


def classify_node(state: AgentState) -> AgentState:
    """
    Classification node: classify emails using ProfileRAG + EmailRAG + LLM
    """
    try:
        import time

        messages = state["messages"]
        classifier_agent = state["classifier_agent"]
        persister_agent = state["persister_agent"]

        count = len(messages)
        logger.info(f"[workflow] classify_start count={count}")
        t0 = time.time()
        state.setdefault("events", []).append(
            {
                "step": "classify_start",
                "message": f"Starting classification of {count} messages",
                "count": count,
            }
        )

        # Filter out messages already classified (via open extension) unless forced
        force = bool(state.get("force_reprocess"))
        to_classify: List[Dict[str, Any]] = []
        skipped_classified = 0
        if force:
            to_classify = list(messages)
        else:
            for msg in messages:
                mid = msg.get("id")
                try:
                    ext = (
                        persister_agent.graph.get_extension(mid, "ai.mail.meta")
                        if mid
                        else None
                    )
                    if ext and (ext.get("classified") or ("priority" in ext)):
                        skipped_classified += 1
                        continue
                except Exception:
                    pass
                to_classify.append(msg)

        logger.info(
            f"[workflow] classify_filter to_classify={len(to_classify)} skipped_already_classified={skipped_classified}"
        )

        # Batch classify only those needing classification
        skip_email_rag = bool(state.get("rag_pending"))
        classified = (
            classifier_agent.batch_classify(
                to_classify,
                rag_workers=2,
                llm_workers=2,
                progress_every=5,
                skip_email_rag=skip_email_rag,
            )
            if to_classify
            else []
        )

        # Update state
        state["classified_emails"] = classified
        duration_ms = int((time.time() - t0) * 1000)
        state["events"].append(
            {
                "step": "classify_done",
                "message": f"Classification done {len(to_classify)} / {count} ({duration_ms} ms), skipped already classified {skipped_classified}",
                "count": len(to_classify),
                "duration_ms": duration_ms,
            }
        )

        return state
    except Exception as e:
        logger.error(f"[workflow] classify_failed: {e}")
        state["errors"].append(f"Classification error: {str(e)}")
        return state


def persist_node(state: AgentState) -> AgentState:
    """
    Persistence node: write classification results back to Outlook
    """
    try:
        import time

        classified_emails = state["classified_emails"]
        persister_agent = state["persister_agent"]

        count = len(classified_emails)
        logger.info(f"[workflow] persist_start count={count}")
        t0 = time.time()
        state.setdefault("events", []).append(
            {
                "step": "persist_start",
                "message": f"Writing back to Outlook: {count} classification results",
                "count": count,
            }
        )

        # Batch persist to Outlook
        persist_results = persister_agent.batch_persist(classified_emails)
        # Aggregate errors into state for visibility
        for r in persist_results:
            errs = (r.get("persist_result", {}) or {}).get("errors")
            if errs:
                for e in errs:
                    state.setdefault("errors", []).append(
                        f"Persist {r.get('message_id')}: {e}"
                    )
        duration_ms = int((time.time() - t0) * 1000)
        state["events"].append(
            {
                "step": "persist_done",
                "message": f"Write-back complete ({duration_ms} ms)",
                "count": count,
                "duration_ms": duration_ms,
                "summary": {
                    "updated": sum(
                        1
                        for r in persist_results
                        if r.get("persist_result", {}).get("categories_updated")
                        or r.get("persist_result", {}).get("extension_added")
                    ),
                    "errors": sum(
                        1
                        for r in persist_results
                        if r.get("persist_result", {}).get("errors")
                    ),
                },
            }
        )

        return state
    except Exception as e:
        logger.error(f"[workflow] persist_failed: {e}")
        state["errors"].append(f"Persistence error: {str(e)}")
        return state


def create_agent_workflow(graph_client, email_rag, profile_rag, llm):
    """
    Create the LangGraph workflow for email processing

    Workflow: Ingest -> Classify -> Persist
    """
    from agents.ingestion_agent import IngestionAgent
    from agents.classifier_agent import ClassifierAgent
    from agents.persister_agent import PersisterAgent

    # Create workflow
    workflow = StateGraph(AgentState)

    # Add nodes
    workflow.add_node("ingest", ingest_node)
    workflow.add_node("classify", classify_node)
    workflow.add_node("persist", persist_node)

    # Add edges
    workflow.set_entry_point("ingest")
    workflow.add_edge("ingest", "classify")
    workflow.add_edge("classify", "persist")
    workflow.add_edge("persist", END)

    # Compile workflow
    return workflow.compile()
