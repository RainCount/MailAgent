"""
FastAPI application for Mail Agent
"""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import os
import msal
import requests
import json
import logging
import threading
import uuid
import time

# Import configurations and clients
from config import (
    CLIENT_ID,
    TENANT_ID,
    SCOPES,
    CACHE_FILE,
    DELTA_LINK_CACHE,
    EMAIL_RAG_URL,
    PROFILE_RAG_URL,
    EMAIL_RAG_API_KEY,
    PROFILE_RAG_API_KEY,
    BAILIAN_API_KEY,
    BAILIAN_API_ENDPOINT,
    BAILIAN_MODEL,
    BASE_CATEGORIES,
    CATEGORY_SYNONYMS,
)
from clients.lightrag_client import LightRAGClient
from clients.bailian_client import BailianClient
from clients.graph_client import GraphClient
from agents.ingestion_agent import IngestionAgent
from agents.classifier_agent import ClassifierAgent
from agents.persister_agent import PersisterAgent
from workflows.agent_workflow import create_agent_workflow, AgentState
from agents.feedback_agent import FeedbackAgent

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
# Reduce noisy transient warnings from urllib3 retries
try:
    logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)
    logging.getLogger("requests.packages.urllib3.connectionpool").setLevel(
        logging.ERROR
    )
except Exception:
    pass

# Create FastAPI app
app = FastAPI(
    title="Mail Agent API",
    description="Intelligent Email Management System with RAG and Multi-Agent Architecture",
    version="2.0.0",
)
# ===== Helpers =====


def _filter_device_scopes(scopes: list[str]) -> list[str]:
    """Remove OIDC-only scopes which are not accepted in MSAL device flow.

    Some authorities do not accept 'openid', 'profile', 'offline_access' as user-provided scopes
    for device code flow. We filter them out and ensure at least one Graph scope is present.
    """
    blocked = {"openid", "profile", "offline_access"}
    filtered = [s for s in scopes if s not in blocked]
    if not filtered:
        # Fallback to a minimal scope to complete login; actual Graph calls will request tokens accordingly.
        filtered = ["User.Read"]
    return filtered


# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ===== Pydantic Models =====


class SyncRequest(BaseModel):
    folder_id: Optional[str] = "inbox"
    force: Optional[bool] = False


class CategoryCreate(BaseModel):
    name: str
    color: Optional[str] = "preset0"


class ChatRequest(BaseModel):
    message: str
    history: Optional[List[Dict[str, str]]] = []


class ProfileUpdate(BaseModel):
    text: Optional[str] = None
    entities: Optional[List[Dict[str, Any]]] = []
    relations: Optional[List[Dict[str, Any]]] = []


class SendEmailRequest(BaseModel):
    to: str
    subject: str
    body: str


class FeedbackRequest(BaseModel):
    message_id: str
    categories: Optional[List[str]] = None
    priority: Optional[str] = None  # High/Medium/Low/Uninteresting
    need_reply: Optional[bool] = None
    recommended_actions: Optional[List[str]] = None
    like_topics: Optional[List[str]] = None
    dislike_topics: Optional[List[str]] = None
    note: Optional[str] = None


# ===== MSAL Helper Functions =====


def _build_msal_app():
    cache = msal.SerializableTokenCache()
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                cache.deserialize(f.read())
        except Exception:
            pass
    app_msal = msal.PublicClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        token_cache=cache,
    )
    return app_msal, cache


def _persist_cache(cache: msal.SerializableTokenCache):
    if cache.has_state_changed:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            f.write(cache.serialize())


def get_access_token(interactive: bool = False):
    app_msal, cache = _build_msal_app()

    accounts = app_msal.get_accounts()
    if accounts:
        # Use filtered scopes for silent acquisition to avoid OIDC scopes error
        result = app_msal.acquire_token_silent(
            _filter_device_scopes(SCOPES), account=accounts[0]
        )
        if result and "access_token" in result:
            return result["access_token"]

    if not interactive:
        raise RuntimeError("login_required")

    flow = app_msal.initiate_device_flow(scopes=_filter_device_scopes(SCOPES))
    if "error" in flow:
        raise Exception(
            f"Failed to create device flow: {flow.get('error_description', flow['error'])}"
        )
    if "user_code" not in flow:
        raise Exception("Failed to create device flow")

    print("\n=== Device Code Login ===")
    print(flow["message"])
    print("=================\n")

    result = app_msal.acquire_token_by_device_flow(flow)
    _persist_cache(cache)
    if "access_token" in result:
        return result["access_token"]
    else:
        raise Exception(
            f"Could not acquire token: {result.get('error_description', result.get('error', 'Unknown error'))}"
        )


def _load_delta_links() -> dict:
    """Load delta links from cache"""
    if os.path.exists(DELTA_LINK_CACHE):
        try:
            with open(DELTA_LINK_CACHE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_delta_links(delta_links: dict):
    """Save delta links to cache"""
    with open(DELTA_LINK_CACHE, "w") as f:
        json.dump(delta_links, f)


def _get_clients(token: str):
    """Initialize all clients"""
    # Provide a token provider so GraphClient can refresh token on 401 during long runs
    token_provider = lambda: get_access_token(interactive=False)
    graph = GraphClient(token, token_provider=token_provider)
    email_rag = LightRAGClient(EMAIL_RAG_URL, api_key=EMAIL_RAG_API_KEY or None)
    profile_rag = LightRAGClient(PROFILE_RAG_URL, api_key=PROFILE_RAG_API_KEY or None)
    llm = BailianClient(BAILIAN_API_KEY, BAILIAN_API_ENDPOINT, BAILIAN_MODEL)
    return graph, email_rag, profile_rag, llm


def _get_agents(graph, email_rag, profile_rag, llm):
    """Initialize all agents"""
    # Pass profile_rag and llm so ingestion can enrich profile for important/flagged mails
    ingestion = IngestionAgent(
        email_rag, profile_rag_client=profile_rag, llm_client=llm
    )
    classifier = ClassifierAgent(
        email_rag,
        profile_rag,
        llm,
        categories=BASE_CATEGORIES,
        synonyms=CATEGORY_SYNONYMS,
    )
    persister = PersisterAgent(graph)
    return ingestion, classifier, persister


# ===== Auth: Device Code Flow (API friendly) =====

# In-memory storage for device code login flows
_DEVICE_FLOWS: dict[str, dict] = {}


def _start_device_flow() -> dict:
    """Start a device code flow and return public details for UI."""
    app_msal, cache = _build_msal_app()
    flow = app_msal.initiate_device_flow(scopes=_filter_device_scopes(SCOPES))
    if "error" in flow:
        raise HTTPException(
            status_code=500, detail=flow.get("error_description", flow["error"])  # type: ignore[index]
        )

    flow_id = str(uuid.uuid4())
    _DEVICE_FLOWS[flow_id] = {
        "status": "pending",
        "flow": flow,
        "message": flow.get("message"),
        "interval": flow.get("interval", 5),
        "expires_in": flow.get("expires_in", 900),
        "user_code": flow.get("user_code"),
        "verification_uri": flow.get("verification_uri")
        or flow.get("verification_uri_complete"),
        "error": None,
    }

    def _worker():
        try:
            result = app_msal.acquire_token_by_device_flow(flow)
            # Persist cache on any state change
            _persist_cache(cache)
            if result and "access_token" in result:
                _DEVICE_FLOWS[flow_id]["status"] = "succeeded"
            else:
                _DEVICE_FLOWS[flow_id]["status"] = "failed"
                _DEVICE_FLOWS[flow_id]["error"] = result.get(
                    "error_description", result.get("error", "Unknown error")
                )
        except Exception as e:
            _DEVICE_FLOWS[flow_id]["status"] = "failed"
            _DEVICE_FLOWS[flow_id]["error"] = str(e)

    threading.Thread(target=_worker, daemon=True).start()
    return {
        "flow_id": flow_id,
        **{
            k: _DEVICE_FLOWS[flow_id][k]
            for k in [
                "message",
                "interval",
                "expires_in",
                "user_code",
                "verification_uri",
            ]
        },
    }


@app.get("/api/auth/status")
async def auth_status():
    """Return whether the app has a valid Graph access token."""
    try:
        _ = get_access_token(interactive=False)
        return {"logged_in": True}
    except RuntimeError:
        return {"logged_in": False}
    except Exception as e:
        logger.warning(f"auth_status error: {e}")
        return {"logged_in": False}


@app.post("/api/auth/device-code")
async def auth_device_code():
    """Initiate device code login and return code + verification uri for the UI."""
    try:
        # If already logged in, short-circuit
        try:
            _ = get_access_token(interactive=False)
            return {"logged_in": True}
        except RuntimeError:
            pass
        return _start_device_flow()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Start device code flow failed: {e}")
        raise HTTPException(status_code=500, detail="failed_to_start_device_flow")


@app.get("/api/auth/flow/{flow_id}")
async def auth_flow_status(flow_id: str):
    """Poll device flow status by id."""
    flow = _DEVICE_FLOWS.get(flow_id)
    if not flow:
        raise HTTPException(status_code=404, detail="flow_not_found")
    return {
        "flow_id": flow_id,
        "status": flow.get("status"),
        "error": flow.get("error"),
    }


@app.post("/api/auth/logout")
async def auth_logout():
    """Clear local MSAL cache and any delta links."""
    try:
        # Remove msal cache
        if os.path.exists(CACHE_FILE):
            try:
                os.remove(CACHE_FILE)
            except Exception:
                pass
        # Clear delta links cache
        if os.path.exists(DELTA_LINK_CACHE):
            try:
                os.remove(DELTA_LINK_CACHE)
            except Exception:
                pass
        # Clear memory flows
        _DEVICE_FLOWS.clear()
        return {"ok": True}
    except Exception as e:
        logger.error(f"Logout failed: {e}")
        raise HTTPException(status_code=500, detail="logout_failed")


# ===== FastAPI Endpoints =====


@app.get("/", response_class=HTMLResponse)
async def root():
    """Root endpoint with API documentation link"""
    return """
    <html>
        <head><title>Mail Agent API</title></head>
        <body>
            <h1>Mail Agent API</h1>
            <p>Intelligent Email Management System</p>
            <ul>
                <li><a href="/docs">API Documentation (Swagger UI)</a></li>
                <li><a href="/redoc">API Documentation (ReDoc)</a></li>
                <li><a href="/login">Login with Microsoft</a></li>
            </ul>
        </body>
    </html>
    """


@app.get("/login", response_class=HTMLResponse)
async def login():
    """Device flow login"""
    try:
        try:
            _ = get_access_token(interactive=False)
            return '<p>Already signed in.</p><p><a href="/send">Go to Send</a></p>'
        except RuntimeError:
            pass

        _ = get_access_token(interactive=True)
        return '<p>Login successful.</p><p><a href="/send">Go to Send</a></p>'
    except Exception as e:
        logger.error(f"Login failed: {e}")
        return "<p>Login failed. Please try again or contact support.</p>"


@app.post("/api/sync")
async def sync_emails(request: SyncRequest):
    """
    Sync emails using delta API

    This endpoint first moves any emails from the Junk folder to Inbox
    (to handle school emails that are auto-forwarded and incorrectly marked as junk),
    then performs the delta sync using the LangGraph workflow.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        # Get clients and agents
        graph, email_rag, profile_rag, llm = _get_clients(token)
        ingestion, classifier, persister = _get_agents(
            graph, email_rag, profile_rag, llm
        )
        logger.info("[sync] initialized clients and agents")
        logger.info(f"[sync] force_reprocess={bool(request.force)}")

        # Move emails from junk folder to inbox (best-effort)
        junk_result = None
        try:
            junk_result = graph.move_junk_to_inbox()
            logger.info(f"Moved {junk_result['moved_count']} emails from junk to inbox")
        except Exception as e:
            logger.warning(f"Failed to process junk folder: {e}")

        # Ensure base master categories exist before we start persisting results
        try:
            persister.ensure_master_categories(BASE_CATEGORIES)
        except Exception as e:
            # Don't fail sync if category ensure fails (may lack MailboxSettings.ReadWrite)
            logger.warning(f"ensure_master_categories skipped/failed: {e}")

        # Load delta links
        delta_links = _load_delta_links()
        delta_link = delta_links.get(request.folder_id)
        logger.info(
            f"[sync] start delta paging for folder='{request.folder_id}', has_delta_link={bool(delta_link)}"
        )

        # Page through delta until we receive a deltaLink (initial full sync)
        all_messages = []
        next_url_or_delta = None
        seen_next_links: set[str] = set()
        empty_streak = 0
        page_count = 0
        try:
            result = graph.get_messages_delta(request.folder_id, delta_link)
            page = result.get("value", [])
            all_messages.extend(page)
            next_url_or_delta = result.get("@odata.nextLink") or result.get(
                "@odata.deltaLink"
            )
            logger.info(
                f"[sync] fetched first page size={len(page)}, nextOrDelta={'delta' if next_url_or_delta and 'deltaLink' in next_url_or_delta else 'next' if next_url_or_delta else 'none'}"
            )
            # Follow @odata.nextLink until @odata.deltaLink is returned
            while next_url_or_delta and "deltaLink" not in next_url_or_delta:
                try:
                    # Loop protection: repeated nextLink or too many pages / empty pages
                    if next_url_or_delta in seen_next_links:
                        logger.warning(
                            "[sync] nextLink repeated; breaking to avoid infinite loop"
                        )
                        break
                    seen_next_links.add(next_url_or_delta)
                    page_count += 1
                    if page_count > 1000:
                        logger.warning(
                            "[sync] page limit (1000) reached; breaking to avoid runaway pagination"
                        )
                        break

                    result = graph.get_messages_delta(
                        request.folder_id, delta_link=next_url_or_delta
                    )
                    page = result.get("value", [])
                    all_messages.extend(page)
                    if not page:
                        empty_streak += 1
                    else:
                        empty_streak = 0
                    next_url_or_delta = result.get("@odata.nextLink") or result.get(
                        "@odata.deltaLink"
                    )
                    logger.info(
                        f"[sync] fetched page size={len(page)}, accumulated={len(all_messages)}, nextOrDelta={'delta' if next_url_or_delta and 'deltaLink' in next_url_or_delta else 'next' if next_url_or_delta else 'none'}"
                    )
                    if (
                        empty_streak >= 5
                        and next_url_or_delta
                        and "deltaLink" not in next_url_or_delta
                    ):
                        logger.warning(
                            "[sync] received 5 consecutive empty pages with nextLink; breaking to avoid loop"
                        )
                        break
                except Exception as page_err:
                    # Log and break out of paging; proceed with what we already have
                    logger.error(
                        f"Delta page fetch failed, proceeding with partial data: {page_err}"
                    )
                    break
        except Exception as e:
            logger.error(f"Delta paging failed: {e}")
            # If we got nothing at all, surface a retriable error; otherwise continue with partial
            if not all_messages:
                raise

        # Determine final delta link
        new_delta_link = (
            next_url_or_delta
            if next_url_or_delta and "deltaLink" in next_url_or_delta
            else None
        )

        logger.info(
            f"[sync] delta paging finished. total_changes={len(all_messages)}, has_new_delta_link={bool(new_delta_link)}"
        )

        # Deduplicate messages by id to avoid double-processing when Graph returns duplicates across pages
        unique_messages: list[dict] = []
        seen_ids: set[str] = set()
        dup_count = 0
        for m in all_messages:
            mid = m.get("id")
            if not mid:
                continue
            if mid in seen_ids:
                dup_count += 1
                continue
            seen_ids.add(mid)
            unique_messages.append(m)
        if dup_count:
            logger.warning(
                f"[sync] removed {dup_count} duplicate messages from delta results"
            )

        if not unique_messages:
            response_data = {"message": "No new messages", "count": 0}
            if junk_result:
                response_data["junk_processed"] = junk_result
            logger.info("[sync] no new messages; returning early")
            return response_data

        # Fetch full details for each message if body isn't present (delta often returns partial)
        detailed_messages: list[dict] = []
        logger.info(f"[sync] fetching full details for {len(unique_messages)} messages")
        t_fetch = time.time()
        for m in unique_messages:
            try:
                if m.get("body") and m.get("from") and m.get("toRecipients"):
                    detailed_messages.append(m)
                else:
                    msg_id = m.get("id")
                    if not msg_id:
                        continue
                    full = graph.get_message(
                        msg_id,
                        select=[
                            "id",
                            "subject",
                            "from",
                            "toRecipients",
                            "receivedDateTime",
                            "body",
                            "hasAttachments",
                            "importance",
                            "flag",
                            "internetMessageHeaders",
                            "conversationId",
                        ],
                    )
                    detailed_messages.append(full)
            except Exception as fe:
                logger.warning(f"Failed to fetch full message detail: {fe}")
            if len(detailed_messages) % 10 == 0:
                logger.info(
                    f"[sync] details progress {len(detailed_messages)}/{len(unique_messages)}"
                )
        logger.info(
            f"[sync] details fetched for {len(detailed_messages)} messages in {int((time.time()-t_fetch)*1000)} ms"
        )

        # Use LangGraph workflow for processing
        workflow = create_agent_workflow(graph, email_rag, profile_rag, llm)

        # Create initial state
        initial_state = {
            "messages": detailed_messages,
            "ingestion_agent": ingestion,
            "classifier_agent": classifier,
            "persister_agent": persister,
            "classified_emails": [],
            "errors": [],
            "events": [],
            # allow forced reprocessing (skip extension-based skips)
            "force_reprocess": bool(request.force),
        }

        # Run workflow
        logger.info(
            f"[sync] invoking agent workflow with {len(detailed_messages)} messages"
        )
        t_wf = time.time()
        final_state = workflow.invoke(initial_state)
        logger.info(
            f"[sync] agent workflow completed in {int((time.time()-t_wf)*1000)} ms"
        )

        # Save new delta link
        if new_delta_link:
            delta_links[request.folder_id] = new_delta_link
            _save_delta_links(delta_links)
            logger.info("[sync] new delta link saved")

        response_data = {
            "message": "Sync completed",
            "count": len(detailed_messages),
            "classified": len(final_state.get("classified_emails", [])),
            "errors": final_state.get("errors", []),
        }
        # Attach progress events if available
        if final_state.get("events"):
            response_data["events"] = final_state["events"]
        if junk_result:
            response_data["junk_processed"] = junk_result

        logger.info(
            f"[sync] response ready: count={response_data['count']}, classified={response_data['classified']}, errors={len(response_data['errors'])}"
        )
        return response_data
    except Exception as e:
        logger.error(f"Sync failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/profile/status")
async def profile_status():
    """
    Check whether basic profile has been initialized.
    Simple heuristic: query ProfileRAG for any content; if none, assume not initialized.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        # Only need ProfileRAG client
        _, _, profile_rag, _ = _get_clients(token)
        # Query a sentinel; prefer checking references as many servers return that even when results is absent
        q = profile_rag.query("profile-check", top_k=2)

        def _initialized_from(resp: Dict[str, Any]) -> bool:
            if not isinstance(resp, dict):
                return False
            # Prefer explicit containers
            if resp.get("results") and len(resp.get("results", [])) > 0:
                return True
            if resp.get("references") and len(resp.get("references", [])) > 0:
                return True
            # Fallback: non-empty response text that doesn't indicate no hits
            txt = str(resp.get("response", ""))
            if (
                txt
                and ("no relevant" not in txt.lower())
                and ("not found" not in txt.lower())
            ):
                return True
            return False

        initialized = _initialized_from(q)
        # Best-effort second probe with a broader query if first is inconclusive
        if not initialized:
            q2 = profile_rag.query("user profile", top_k=2)
            initialized = _initialized_from(q2)

        return {"initialized": initialized}
    except Exception as e:
        logger.warning(f"Profile status check failed: {e}")
        # Don't block UI; assume not initialized on failure
        return {"initialized": False}


@app.get("/api/lightrag/track/{server}/{track_id}")
async def lightrag_track_status(server: str, track_id: str):
    """
    Query LightRAG insert track status.
    server: "email" | "profile"
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        email_rag = LightRAGClient(EMAIL_RAG_URL, api_key=EMAIL_RAG_API_KEY or None)
        profile_rag = LightRAGClient(
            PROFILE_RAG_URL, api_key=PROFILE_RAG_API_KEY or None
        )

        client = email_rag if server.lower() == "email" else profile_rag
        status_resp = client.get_track_status(track_id)
        return status_resp
    except Exception as e:
        logger.error(f"Track status failed: {e}")
        raise HTTPException(status_code=500, detail="track_status_failed")


@app.get("/api/emails")
async def list_emails(
    category: Optional[str] = None,
    priority: Optional[str] = None,
    is_read: Optional[bool] = None,
    flagged: Optional[bool] = None,
    q: Optional[str] = None,
    top: int = 50,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
):
    """List emails with classification info"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)

        # Build filter
        select_fields = [
            "id",
            "subject",
            "from",
            "receivedDateTime",
            "bodyPreview",
            "categories",
            "importance",
            "hasAttachments",
            "isRead",
            "flag",
        ]
        # Expand only our AI metadata extension to support priority filtering in UI
        # NOTE: For open extensions, filter by id (which equals extensionName)
        expand_extensions = "extensions($filter=id eq 'ai.mail.meta')"
        # Determine paging
        effective_page_size = int(page_size or top or 50)
        if effective_page_size <= 0:
            effective_page_size = 50
        effective_page = int(page or 1)
        if effective_page <= 0:
            effective_page = 1

        skip = (effective_page - 1) * effective_page_size

        base_url = (
            "https://graph.microsoft.com/v1.0/me/messages"
            f"?$top={effective_page_size}"
            f"&$select={','.join(select_fields)}"
            f"&$expand={expand_extensions}"
            "&$orderby=receivedDateTime desc"
        )

        # Build $filter (combine with and)
        filters: list[str] = []
        if category:
            filters.append(f"categories/any(c:c eq '{category}')")
        if is_read is not None:
            filters.append(f"isRead eq {'true' if is_read else 'false'}")
        if flagged is not None:
            # Graph uses flag/flagStatus in {'notFlagged','complete','flagged'}
            if flagged:
                filters.append("flag/flagStatus eq 'flagged'")
            else:
                filters.append("flag/flagStatus ne 'flagged'")

        url = base_url
        if skip > 0 and not priority:
            # Only use $skip when not doing priority filtering (which requires custom pagination)
            url += f"&$skip={skip}"

        if filters:
            url += f"&$filter={' and '.join(filters)}"

        # Full-text search
        headers = graph.headers.copy()
        if q:
            # Use $search (requires ConsistencyLevel: eventual)
            # Quotes are required around search term per Graph docs
            safe_q = q.replace('"', '\\"')
            url += f'&$search="{safe_q}"'
            headers["ConsistencyLevel"] = "eventual"

        try:
            # Use GraphClient session with retries
            # Two paths: plain paging vs extension-priority-aware paging
            if not priority:
                response = graph.session.get(
                    url, headers=headers, timeout=graph.timeout
                )
                response.raise_for_status()
                payload = response.json()
                emails = payload.get("value", [])
                # Normalize open extensions
                for m in emails:
                    try:
                        exts = m.get("extensions") or []
                        if isinstance(exts, list):
                            for ext in exts:
                                if not isinstance(ext, dict):
                                    continue
                                if "extensionName" not in ext and ext.get("id"):
                                    ext["extensionName"] = ext.get("id")
                                name = str(ext.get("extensionName", "")) or str(
                                    ext.get("id", "")
                                )
                                if "ai.mail.meta" in name:
                                    ext["extensionName"] = "ai.mail.meta"
                    except Exception:
                        pass
                # Heuristic has_more: if we received a full page, assume more
                has_more = len(emails) == effective_page_size
                return {
                    "emails": emails,
                    "count": len(emails),
                    "page": effective_page,
                    "page_size": effective_page_size,
                    "has_more": has_more,
                }

            # Priority filtering path: we need to collect matches across pages then paginate
            # We don't rely on $skip here to avoid skipping non-matching items.
            # Start from first page of the filtered query
            collect_top = max(effective_page_size, 25)
            url_pri = base_url.replace(
                f"$top={effective_page_size}", f"$top={collect_top}"
            )
            if filters:
                url_pri += f"&$filter={' and '.join(filters)}"
            if q:
                safe_q = q.replace('"', '\\"')
                url_pri += f'&$search="{safe_q}"'
            next_url = url_pri
            required_start = skip
            required_count = effective_page_size
            matched: list[dict] = []
            seen_pages = 0
            max_pages = 50  # safety cap
            total_matched_est = 0
            while (
                next_url
                and seen_pages < max_pages
                and len(matched) < (required_start + required_count)
            ):
                seen_pages += 1
                page_resp = graph.session.get(
                    next_url, headers=headers, timeout=graph.timeout
                )
                page_resp.raise_for_status()
                payload = page_resp.json()
                batch = payload.get("value", [])
                # Normalize extensions and filter by priority
                for m in batch:
                    try:
                        exts = m.get("extensions") or []
                        if isinstance(exts, list):
                            for ext in exts:
                                if not isinstance(ext, dict):
                                    continue
                                if "extensionName" not in ext and ext.get("id"):
                                    ext["extensionName"] = ext.get("id")
                                name = str(ext.get("extensionName", "")) or str(
                                    ext.get("id", "")
                                )
                                if "ai.mail.meta" in name:
                                    ext["extensionName"] = "ai.mail.meta"
                        # match priority
                        meta = None
                        for ext in exts:
                            if (
                                isinstance(ext, dict)
                                and ext.get("extensionName") == "ai.mail.meta"
                            ):
                                meta = ext
                                break
                        if meta and str(meta.get("priority")) == str(priority):
                            matched.append(m)
                    except Exception:
                        # if extension structure unexpected, skip
                        continue
                # page forward
                next_url = payload.get("@odata.nextLink")
                # Rough estimate for has_more if next exists
                if next_url:
                    total_matched_est = max(total_matched_est, len(matched) + 1)

            # Slice out requested page
            page_slice = matched[required_start : required_start + required_count]
            has_more = len(matched) > (required_start + required_count) or bool(
                next_url
            )
            return {
                "emails": page_slice,
                "count": len(page_slice),
                "page": effective_page,
                "page_size": effective_page_size,
                "has_more": has_more,
                "filtered_by_priority": True,
            }
        except Exception as e:
            logger.warning(f"List emails with $expand failed (will fallback): {e}")
            # Fallback without $expand: we will call per-message extension API to attach ai.mail.meta
            # Fallback path: fetch a smaller page and attach ai.mail.meta manually, optionally filter by priority
            fallback_url = (
                "https://graph.microsoft.com/v1.0/me/messages"
                f"?$top={min(effective_page_size, 20)}"
                f"&$select={','.join(select_fields)}"
                "&$orderby=receivedDateTime desc"
            )
            if filters:
                fallback_url += f"&$filter={' and '.join(filters)}"
            if skip > 0 and not priority:
                fallback_url += f"&$skip={skip}"
            if q:
                safe_q = q.replace('"', '\\"')
                fallback_url += f'&$search="{safe_q}"'
            response2 = graph.session.get(
                fallback_url, headers=headers, timeout=graph.timeout
            )
            response2.raise_for_status()
            page_payload = response2.json()
            emails_batch = page_payload.get("value", [])

            def attach_and_match(batch: list[dict]) -> list[dict]:
                out: list[dict] = []
                attached_local = 0
                for m in batch:
                    try:
                        mid = m.get("id")
                        if not mid:
                            continue
                        ext = graph.get_extension(mid, "ai.mail.meta")
                        if ext is not None:
                            if "extensionName" not in ext:
                                ext["extensionName"] = "ai.mail.meta"
                            m["extensions"] = [ext]
                            attached_local += 1
                        if not priority:
                            out.append(m)
                        else:
                            if ext is not None and str(ext.get("priority")) == str(
                                priority
                            ):
                                out.append(m)
                    except Exception:
                        # ignore per-message extension errors
                        if not priority:
                            out.append(m)
                if attached_local:
                    logger.info(
                        f"[emails] fallback attached extensions for {attached_local}/{len(batch)} messages"
                    )
                return out

            if not priority:
                emails = attach_and_match(emails_batch)
                has_more = len(emails) == min(effective_page_size, 20)
                return {
                    "emails": emails,
                    "count": len(emails),
                    "degraded": True,
                    "page": effective_page,
                    "page_size": min(effective_page_size, 20),
                    "has_more": has_more,
                }

            # Priority path with fallback: iterate subsequent pages until enough matches
            # Use @odata.nextLink when available
            matched: list[dict] = attach_and_match(emails_batch)
            next_url = page_payload.get("@odata.nextLink")
            seen_pages = 1
            max_pages = 50
            required_start = skip
            required_count = effective_page_size
            while (
                next_url
                and seen_pages < max_pages
                and len(matched) < (required_start + required_count)
            ):
                seen_pages += 1
                r = graph.session.get(next_url, headers=headers, timeout=graph.timeout)
                r.raise_for_status()
                p = r.json()
                matched.extend(attach_and_match(p.get("value", [])))
                next_url = p.get("@odata.nextLink")
            page_slice = matched[required_start : required_start + required_count]
            has_more = len(matched) > (required_start + required_count) or bool(
                next_url
            )
            return {
                "emails": page_slice,
                "count": len(page_slice),
                "degraded": True,
                "page": effective_page,
                "page_size": effective_page_size,
                "has_more": has_more,
                "filtered_by_priority": True,
            }
    except Exception as e:
        logger.error(f"List emails failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/email_stats")
async def email_stats(
    category: Optional[str] = None,
    priority: Optional[str] = None,
):
    """Return total and unread counts for current filters (category / priority).

    - When only category is provided (or none): use Graph $count for fast counts.
    - When priority is provided: iterate pages with $expand extensions and match ai.mail.meta.priority.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)

        # If no priority filter, we can leverage $count directly
        if not priority:
            base_url = (
                "https://graph.microsoft.com/v1.0/me/messages"
                "?$top=1&$select=id,isRead&$count=true"
            )
            filters: list[str] = []
            if category:
                filters.append(f"categories/any(c:c eq '{category}')")
            url_total = base_url
            url_unread = base_url
            if filters:
                filt = " and ".join(filters)
                url_total += f"&$filter={filt}"
                url_unread += f"&$filter={filt} and isRead eq false"
            else:
                url_unread += f"&$filter=isRead eq false"

            headers = graph.headers.copy()
            headers["ConsistencyLevel"] = "eventual"

            r_total = graph.session.get(url_total, headers=headers, timeout=graph.timeout)
            r_total.raise_for_status()
            p_total = r_total.json()
            total = int(p_total.get("@odata.count", 0))

            r_unread = graph.session.get(url_unread, headers=headers, timeout=graph.timeout)
            r_unread.raise_for_status()
            p_unread = r_unread.json()
            unread = int(p_unread.get("@odata.count", 0))

            return {"total": total, "unread": unread}

        # Priority present: iterate and match by extension value
        # Use minimal select + expand extensions for ai.mail.meta
        select_fields = ["id", "isRead"]
        expand_extensions = "extensions($filter=id eq 'ai.mail.meta')"
        top = 50
        base_url = (
            "https://graph.microsoft.com/v1.0/me/messages"
            f"?$top={top}"
            f"&$select={','.join(select_fields)}"
            f"&$expand={expand_extensions}"
            "&$orderby=receivedDateTime desc"
        )
        filters: list[str] = []
        if category:
            filters.append(f"categories/any(c:c eq '{category}')")
        url = base_url
        if filters:
            url += f"&$filter={' and '.join(filters)}"

        total = 0
        unread = 0
        next_url = url
        seen_pages = 0
        max_pages = 500  # safety cap

        headers = graph.headers.copy()
        while next_url and seen_pages < max_pages:
            seen_pages += 1
            resp = graph.session.get(next_url, headers=headers, timeout=graph.timeout)
            resp.raise_for_status()
            payload = resp.json()
            batch = payload.get("value", [])
            for m in batch:
                try:
                    exts = m.get("extensions") or []
                    match_meta = None
                    for ext in exts:
                        if not isinstance(ext, dict):
                            continue
                        # Normalize id->extensionName
                        if "extensionName" not in ext and ext.get("id"):
                            ext["extensionName"] = ext.get("id")
                        name = str(ext.get("extensionName", "")) or str(ext.get("id", ""))
                        if "ai.mail.meta" in name:
                            ext["extensionName"] = "ai.mail.meta"
                            match_meta = ext
                            break
                    if match_meta and str(match_meta.get("priority")) == str(priority):
                        total += 1
                        if not bool(m.get("isRead")):
                            unread += 1
                except Exception:
                    # ignore ill-formed
                    continue
            next_url = payload.get("@odata.nextLink")

        return {"total": total, "unread": unread}
    except Exception as e:
        logger.error(f"Email stats failed: {e}")
        raise HTTPException(status_code=500, detail="email_stats_failed")


@app.get("/api/emails/{message_id}")
async def get_email(message_id: str):
    """Get single email with full details"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)
        # Prefer selecting commonly used fields for performance
        message = graph.get_message(
            message_id,
            select=[
                "id",
                "subject",
                "from",
                "receivedDateTime",
                "body",
                "bodyPreview",
                "categories",
                "importance",
                "hasAttachments",
                "isRead",
                "flag",
                "toRecipients",
            ],
        )

        # Try to get our AI metadata extension first (most reliable path)
        try:
            extensions: list[dict] = []
            try:
                ai_ext = graph.get_extension(message_id, "ai.mail.meta")
                if ai_ext is not None:
                    if isinstance(ai_ext, dict):
                        if "extensionName" not in ai_ext:
                            ai_ext["extensionName"] = "ai.mail.meta"
                        extensions.append(ai_ext)
            except Exception:
                # ignore and fallback to listing
                pass

            # Fallback: list all extensions and normalize names; keep everything (frontend will pick ai.mail.meta)
            if not extensions:
                try:
                    ext_url = f"https://graph.microsoft.com/v1.0/me/messages/{message_id}/extensions"
                    # Use session with retries/timeouts from GraphClient
                    ext_response = graph.session.get(
                        ext_url, headers=graph.headers, timeout=graph.timeout
                    )
                    ext_response.raise_for_status()
                    values = ext_response.json().get("value", [])
                    norm = []
                    for ext in values:
                        if not isinstance(ext, dict):
                            continue
                        if "extensionName" not in ext and ext.get("id"):
                            ext["extensionName"] = ext.get("id")
                        name = str(ext.get("extensionName", "")) or str(
                            ext.get("id", "")
                        )
                        if "ai.mail.meta" in name:
                            ext["extensionName"] = "ai.mail.meta"
                        norm.append(ext)
                    extensions = norm
                except Exception:
                    # On any failure, leave extensions empty
                    extensions = []

            message["extensions"] = extensions
        except Exception:
            message["extensions"] = message.get("extensions", []) or []

        return message
    except Exception as e:
        logger.error(f"Get email failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class ReadStateRequest(BaseModel):
    is_read: Optional[bool] = True


@app.post("/api/emails/{message_id}/read")
async def set_email_read_state(message_id: str, request: ReadStateRequest):
    """Mark email as read/unread (default: read)."""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)
        is_read = True if request.is_read is None else bool(request.is_read)
        _ = graph.set_read_state(message_id, is_read=is_read)
        return {"id": message_id, "isRead": is_read}
    except Exception as e:
        logger.error(f"Set email read state failed: {e}")
        raise HTTPException(status_code=500, detail="failed_to_set_read_state")


@app.get("/api/categories")
async def list_categories():
    """List master categories"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)
        categories = graph.list_master_categories()
        return {"categories": categories}
    except Exception as e:
        logger.error(f"List categories failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/categories")
async def create_category(request: CategoryCreate):
    """Create new category"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)
        category = graph.create_master_category(request.name, request.color)
        return category
    except Exception as e:
        logger.error(f"Create category failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/junk/move")
async def move_junk_emails():
    """
    Move emails from Junk folder to Inbox

    This endpoint moves all emails from the JunkEmail folder to Inbox.
    Useful for school emails that are auto-forwarded and incorrectly marked as junk.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph = GraphClient(token)
        result = graph.move_junk_to_inbox()

        # Don't expose detailed error messages for security
        error_count = len(result.get("errors", []))

        return {
            "message": "Junk emails processed",
            "moved_count": result["moved_count"],
            "total_found": result["total_found"],
            "error_count": error_count,
        }
    except Exception as e:
        logger.error(f"Move junk emails failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to process junk emails")


@app.post("/api/chat")
async def chat(request: ChatRequest):
    """
    Chat with agent using LangGraph workflow

    The chat agent uses LangGraph to orchestrate tool calls and manage conversation state.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        # Get clients
        graph, email_rag, profile_rag, llm = _get_clients(token)

        # Use LangGraph workflow for chat
        from workflows.chat_workflow import create_chat_workflow

        workflow = create_chat_workflow(graph, email_rag, profile_rag, llm)

        # Create initial state
        initial_state = {
            "user_message": request.message,
            "conversation_history": request.history,
            "response": {},
            "tool_calls": [],
            "tool_results": [],
            "graph_client": graph,
            "email_rag_client": email_rag,
            "profile_rag_client": profile_rag,
            "llm_client": llm,
        }

        # Run workflow
        final_state = workflow.invoke(initial_state)

        return final_state.get("response", {})
    except Exception as e:
        logger.error(f"Chat failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/profile")
async def update_profile(request: ProfileUpdate):
    """
    Update user profile in ProfileRAG
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        _, _, profile_rag, _ = _get_clients(token)

        # Write text to ProfileRAG
        if request.text:
            profile_rag.insert_documents([request.text])

        # Update graph
        if request.entities or request.relations:
            profile_rag.upsert_graph(request.entities, request.relations)

        return {"message": "Profile updated successfully"}
    except Exception as e:
        logger.error(f"Update profile failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/feedback")
async def apply_feedback(request: FeedbackRequest):
    """
    Apply user feedback: update Outlook categories/extension and enrich ProfileRAG.
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph, _, profile_rag, _ = _get_clients(token)
        agent = FeedbackAgent(graph, profile_rag)
        result = agent.apply(request.model_dump())
        return {"ok": True, **result}
    except Exception as e:
        logger.error(f"Apply feedback failed: {e}")
        raise HTTPException(status_code=500, detail="feedback_failed")


@app.post("/api/classify/{message_id}")
async def classify_single_email(message_id: str):
    """
    Classify a single email manually
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph, email_rag, profile_rag, llm = _get_clients(token)
        ingestion, classifier, persister = _get_agents(
            graph, email_rag, profile_rag, llm
        )

        # Get message
        message = graph.get_message(message_id)

        # Standardize and classify
        standardized = ingestion.standardize_message(message)
        classification = classifier.classify_email(standardized)

        # Persist
        persister.persist_classification(message_id, classification)

        # Sanitize classification result to avoid exposing error details
        safe_classification = {
            "categories": classification.get("categories", []),
            "priority": classification.get("priority", "Uninteresting"),
            "need_reply": classification.get("need_reply", False),
            "recommended_actions": classification.get("recommended_actions", []),
                "reason": (
                classification.get("reason", "Classification complete")
                if not classification.get("reason", "").startswith("Classification failed")
                else "Classification complete"
            ),
        }

        return {"classification": safe_classification}
    except Exception as e:
        logger.error(f"Classify email failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to classify email")


@app.post("/api/reprocess/{message_id}")
async def reprocess_email(message_id: str, force: Optional[bool] = True):
    """
    Force re-ingest (EmailRAG) and re-classify a single email, then persist results.

    Query param 'force' controls whether to re-ingest even if previously marked as ingested (default: True).
    """
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    try:
        graph, email_rag, profile_rag, llm = _get_clients(token)
        ingestion, classifier, persister = _get_agents(
            graph, email_rag, profile_rag, llm
        )

        # Fetch full message
        message = graph.get_message(message_id)

        events: list[dict] = []
        track_id = None

        # Re-ingest if forced (or if not previously ingested)
        do_ingest = bool(force)
        if not do_ingest:
            try:
                ext = graph.get_extension(message_id, "ai.mail.meta")
                do_ingest = not (
                    ext and (ext.get("rag_inserted") or ext.get("rag_track_id"))
                )
            except Exception:
                do_ingest = True  # best-effort

        if do_ingest:
            try:
                tids = ingestion.ingest_messages([message])
                if tids:
                    track_id = tids[0]
                persister.mark_ingested(message_id, track_id)
                events.append(
                    {
                        "step": "ingest_enqueue",
                        "message": "EmailRAG async indexing enqueued (single)",
                        "track_ids": [track_id] if track_id else [],
                    }
                )
            except Exception as e:
                # Don't block classification on ingest failure
                events.append(
                        {
                        "step": "ingest_failed",
                        "message": f"Ingest failed (single): {str(e)}",
                    }
                )

        # Standardize and classify
        standardized = ingestion.standardize_message(message)
        
        # Enrich profile for important/flagged emails
        imp = str(standardized.get("importance", "")).lower()
        flag = str(standardized.get("flag_status", "")).lower()
        if flag == "flagged" or imp == "high":
            ingestion.analyze_and_update_profile(standardized)
            
        classification = classifier.classify_email(standardized)
        persister.persist_classification(message_id, classification)

        safe_classification = {
            "categories": classification.get("categories", []),
            "priority": classification.get("priority", "Uninteresting"),
            "need_reply": classification.get("need_reply", False),
            "recommended_actions": classification.get("recommended_actions", []),
                "reason": (
                classification.get("reason", "Classification complete")
                if not classification.get("reason", "").startswith("Classification failed")
                else "Classification complete"
            ),
        }

        return {
            "message": "Reprocess completed",
            "classification": safe_classification,
            "track_id": track_id,
            "events": events,
        }
    except Exception as e:
        logger.error(f"Reprocess email failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to reprocess email")


# ===== Legacy Endpoints for Backward Compatibility =====


@app.get("/send", response_class=HTMLResponse)
async def send_email_form():
    """GET form for sending email"""
    login_hint = ""
    try:
        _ = get_access_token(interactive=False)
    except RuntimeError:
        login_hint = '<p style="color:#b45309">You are not signed in. Please <a href="/login">login</a> first.</p>'

    html = f"""
        <html>
        <head><title>Send Mail</title></head>
        <body>
            {login_hint}
            <h3>Send a test mail (POST /send)</h3>
            <form method="post">
                <div>
                    <label>To: <input type="email" name="to" required /></label>
                </div>
                <div>
                    <label>Subject: <input type="text" name="subject" required /></label>
                </div>
                <div>
                    <label>Body:<br/><textarea name="body" rows="6" cols="60" required></textarea></label>
                </div>
                <button type="submit">Send</button>
            </form>
            <p>Alternatively, POST JSON: {{"to":"...","subject":"...","body":"..."}}</p>
        </body>
        </html>
    """
    return html


@app.post("/send")
async def send_email(request: Request):
    """POST to send email"""
    try:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            data = await request.json()
        else:
            form_data = await request.form()
            data = dict(form_data)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid request")

    to = data.get("to")
    subject = data.get("subject")
    body = data.get("body")

    if not all([to, subject, body]):
        raise HTTPException(
            status_code=400, detail="Missing required fields: to, subject, body"
        )

    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        if "application/json" in content_type:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
            )
        else:
            return HTMLResponse(
                '<p>Login required. Please <a href="/login">login</a> first.</p>',
                status_code=401,
            )

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    email_data = {
        "message": {
            "subject": subject,
            "body": {"contentType": "Text", "content": body},
            "toRecipients": [{"emailAddress": {"address": to}}],
        }
    }

    response = requests.post(
        "https://graph.microsoft.com/v1.0/me/sendMail?saveToSentItems=true",
        headers=headers,
        json=email_data,
    )

    if response.status_code == 202:
        if "application/json" in content_type:
            return {"message": "Email sent successfully"}
        else:
            return HTMLResponse(
                '<p>Email sent successfully.</p><p><a href="/send">Back</a></p>'
            )
    else:
        try:
            error_detail = response.json()
        except Exception:
            error_detail = response.text
        raise HTTPException(status_code=response.status_code, detail=error_detail)


@app.get("/receive")
async def receive_emails():
    """Get recent emails"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    headers = {"Authorization": f"Bearer {token}"}

    response = requests.get(
        "https://graph.microsoft.com/v1.0/me/messages?$top=10", headers=headers
    )

    if response.status_code == 200:
        emails = response.json().get("value", [])
        return emails
    else:
        try:
            error_detail = response.json()
        except Exception:
            error_detail = response.text
        raise HTTPException(status_code=response.status_code, detail=error_detail)


@app.get("/sent")
async def list_sent_items():
    """List sent items"""
    try:
        token = get_access_token(interactive=False)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="login_required"
        )

    headers = {"Authorization": f"Bearer {token}"}
    url = (
        "https://graph.microsoft.com/v1.0/me/mailFolders/SentItems/messages"
        "?$top=10&$select=subject,from,toRecipients,sentDateTime,conversationId"
        "&$orderby=sentDateTime desc"
    )
    response = requests.get(url, headers=headers)

    if response.status_code == 200:
        return response.json().get("value", [])
    else:
        try:
            error_detail = response.json()
        except Exception:
            error_detail = response.text
        raise HTTPException(status_code=response.status_code, detail=error_detail)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=5000)
