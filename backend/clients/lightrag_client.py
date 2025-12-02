"""
LightRAG Server Client
Handles interactions with EmailRAG and ProfileRAG servers
"""

import requests
from typing import Dict, List, Any, Optional
import logging
from requests.adapters import HTTPAdapter

try:
    from urllib3.util.retry import Retry  # type: ignore
except Exception:  # pragma: no cover
    from requests.packages.urllib3.util.retry import Retry  # type: ignore

logger = logging.getLogger(__name__)


class LightRAGClient:
    """Client for LightRAG Server API (HKUDS/LightRAG compatible)

    Notes:
    - Supports X-API-Key header when the server is protected by API key
    - Aligns endpoints with official server routers:
        - Documents: /documents/texts, /documents/text, /documents/track_status/{track_id}
        - Query: /query (non-stream)
        - Graph: /graph/entity/create, /graph/relation/create
    """

    def __init__(self, base_url: str, api_key: Optional[str] = None, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        # Prepare default headers (inject API key if provided)
        self._headers = {"X-API-Key": api_key} if api_key else {}
        # Shared session with retries and backoff for transient failures
        self.session = requests.Session()
        retry = Retry(
            total=3,
            connect=3,
            read=3,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _post(self, path: str, json: Dict[str, Any]) -> requests.Response:
        return self.session.post(
            f"{self.base_url}{path}",
            json=json,
            headers=self._headers,
            timeout=self.timeout,
        )

    def _get(self, path: str) -> requests.Response:
        return self.session.get(
            f"{self.base_url}{path}", headers=self._headers, timeout=self.timeout
        )

    def insert_documents(
        self, texts: List[str], file_sources: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Bulk insert texts into LightRAG
        POST /documents/texts

        Request body: {"texts": [str, ...], "file_sources": [str, ...]?}
        Response: {"status": "success|duplicated|partial_success|failure", "message": str, "track_id": str}
        """
        try:
            payload: Dict[str, Any] = {"texts": texts}
            if file_sources is not None:
                payload["file_sources"] = file_sources
            response = self._post("/documents/texts", json=payload)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to insert documents: {e}")
            raise

    def insert_text(
        self, text: str, file_source: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Insert a single text into LightRAG
        POST /documents/text
        """
        try:
            payload: Dict[str, Any] = {"text": text}
            if file_source is not None:
                payload["file_source"] = file_source
            response = self._post("/documents/text", json=payload)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to insert text: {e}")
            raise

    def query(
        self,
        query: str,
        mode: str = "mix",
        top_k: int = 5,
        enable_rerank: Optional[bool] = True,
        include_references: bool = True,
    ) -> Dict[str, Any]:
        """
        Query RAG with semantic + graph search
        POST /query
        According to LightRAG server API, query is a POST request
        Supported modes: naive, local, global, hybrid
        """
        try:
            normalized_query = query.replace("\r\n", "\n").replace(", ", ", ")
            payload: Dict[str, Any] = {
                "query": normalized_query,
                "mode": mode,
                "only_need_context": False,
                "top_k": top_k,
                "include_references": include_references,
            }
            if enable_rerank is not None:
                payload["enable_rerank"] = enable_rerank
            response = self._post("/query", json=payload)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to query RAG: {e}")
            raise

    def create_entity(
        self, name: str, entity_type: str, description: str = ""
    ) -> Dict[str, Any]:
        """
        Create an entity
        POST /graph/entity/create
        """
        try:
            payload = {
                "entity_name": name,
                "entity_data": {"entity_type": entity_type, "description": description},
            }
            response = self._post("/graph/entity/create", json=payload)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to create entity: {e}")
            raise

    def create_relation(
        self, source: str, target: str, relation_type: str, weight: float = 1.0
    ) -> Dict[str, Any]:
        """
        Create a relation
        POST /graph/relation/create
        """
        try:
            payload = {
                "source_entity": source,
                "target_entity": target,
                # Map relation_type to description/keywords for server schema
                "relation_data": {
                    "description": relation_type,
                    "keywords": relation_type,
                    "weight": weight,
                },
            }
            response = self._post("/graph/relation/create", json=payload)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to create relation: {e}")
            raise

    def upsert_graph(
        self, entities: List[Dict[str, Any]], relations: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Upsert entities and relations in bulk (calls create endpoints one by one for compatibility with official service)
        """
        try:
            results: Dict[str, Any] = {"entities": [], "relations": []}

            created_entity_names = set()

            # Upsert entities if provided (map legacy shape -> server shape)
            if entities:
                for ent in entities:
                    name = (
                        ent.get("name")
                        or ent.get("entity_name")
                        or ent.get("id")
                        or ent.get("title")
                    )
                    if not name:
                        results["entities"].append(
                            {
                                "success": False,
                                "error": "entity missing name",
                                "input": ent,
                            }
                        )
                        continue
                    entity_type = ent.get("type") or ent.get("entity_type") or "topic"
                    # merge additional fields into entity_data
                    entity_data = {
                        k: v
                        for k, v in ent.items()
                        if k
                        not in (
                            "name",
                            "entity_name",
                            "type",
                            "entity_type",
                            "id",
                            "title",
                        )
                    }
                    entity_data.setdefault("entity_type", entity_type)
                    entity_data.setdefault("description", ent.get("description", ""))
                    try:
                        resp = self._post(
                            "/graph/entity/create",
                            json={"entity_name": name, "entity_data": entity_data},
                        )
                        resp.raise_for_status()
                        results["entities"].append(
                            {"success": True, "data": resp.json()}
                        )
                        created_entity_names.add(name)
                    except requests.HTTPError as he:  # type: ignore[attr-defined]
                        # Include response text for diagnosability
                        err_text = (
                            getattr(he.response, "text", "")
                            if hasattr(he, "response")
                            else ""
                        )
                        logger.error(
                            f"Failed to create entity '{name}': {he} {err_text}"
                        )
                        results["entities"].append(
                            {
                                "success": False,
                                "name": name,
                                "error": str(he),
                                "response": err_text,
                            }
                        )
                    except Exception as e:
                        logger.error(f"Failed to create entity '{name}': {e}")
                        results["entities"].append(
                            {"success": False, "name": name, "error": str(e)}
                        )

            # Upsert relations if provided (map legacy shape -> server shape)
            if relations:
                for rel in relations:
                    # Robustly map possible keys produced by LLM
                    src = (
                        rel.get("source")
                        or rel.get("source_entity")
                        or rel.get("src_id")
                        or rel.get("from")
                        or rel.get("subject")
                    )
                    tgt = (
                        rel.get("target")
                        or rel.get("target_entity")
                        or rel.get("tgt_id")
                        or rel.get("to")
                        or rel.get("object")
                    )
                    if not src or not tgt:
                        results["relations"].append(
                            {
                                "success": False,
                                "error": "relation missing source or target",
                                "input": rel,
                            }
                        )
                        continue
                    # Ensure entities exist; if not, create minimally
                    for name in (src, tgt):
                        if name not in created_entity_names:
                            try:
                                resp_ent = self._post(
                                    "/graph/entity/create",
                                    json={
                                        "entity_name": name,
                                        "entity_data": {
                                            "entity_type": rel.get(
                                                "entity_type", "topic"
                                            ),
                                            "description": rel.get(
                                                "entity_description", ""
                                            ),
                                        },
                                    },
                                )
                                # If duplicate exists, server may still return 200 or 400; best-effort
                                if resp_ent.status_code < 500:
                                    created_entity_names.add(name)
                            except Exception as e:
                                logger.warning(
                                    f"Best-effort entity ensure failed for '{name}': {e}"
                                )

                    weight = rel.get("weight", 1.0)
                    desc = (
                        rel.get("description")
                        or rel.get("type")
                        or rel.get("relation_type")
                        or "related_to"
                    )
                    keywords = rel.get("keywords") or desc
                    relation_data = {
                        k: v
                        for k, v in rel.items()
                        if k
                        not in (
                            "source",
                            "source_entity",
                            "src_id",
                            "from",
                            "subject",
                            "target",
                            "target_entity",
                            "tgt_id",
                            "to",
                            "object",
                        )
                    }
                    relation_data.setdefault("description", desc)
                    relation_data.setdefault("keywords", keywords)
                    relation_data.setdefault("weight", weight)
                    try:
                        resp = self._post(
                            "/graph/relation/create",
                            json={
                                "source_entity": src,
                                "target_entity": tgt,
                                "relation_data": relation_data,
                            },
                        )
                        resp.raise_for_status()
                        results["relations"].append(
                            {"success": True, "data": resp.json()}
                        )
                    except requests.HTTPError as he:  # type: ignore[attr-defined]
                        err_text = (
                            getattr(he.response, "text", "")
                            if hasattr(he, "response")
                            else ""
                        )
                        logger.error(
                            f"Failed to create relation '{src}' -> '{tgt}': {he} {err_text}"
                        )
                        results["relations"].append(
                            {
                                "success": False,
                                "source": src,
                                "target": tgt,
                                "error": str(he),
                                "response": err_text,
                            }
                        )
                    except Exception as e:
                        logger.error(
                            f"Failed to create relation '{src}' -> '{tgt}': {e}"
                        )
                        results["relations"].append(
                            {
                                "success": False,
                                "source": src,
                                "target": tgt,
                                "error": str(e),
                            }
                        )

            return results
        except Exception as e:
            logger.error(f"Failed to upsert graph: {e}")
            raise

    def get_track_status(self, track_id: str) -> Dict[str, Any]:
        """
        Query insert task progress
        GET /documents/track_status/{track_id}
        """
        try:
            response = self._get(f"/documents/track_status/{track_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to get track status: {e}")
            raise
