"""
Ingestion Agent
Pulls, cleans, and standardizes emails, then writes to EmailRAG
"""

import logging
import re
from typing import Dict, List, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class IngestionAgent:
    """Handles email ingestion and standardization, with optional profile enrichment"""

    def __init__(self, email_rag_client, profile_rag_client=None, llm_client=None):
        self.email_rag = email_rag_client
        # Optional clients for profile enrichment when important/flagged
        self.profile_rag = profile_rag_client
        self.llm = llm_client

    def extract_email_domain(self, email_address: str) -> str:
        """Extract domain from email address"""
        try:
            return email_address.split("@")[1] if "@" in email_address else ""
        except Exception:
            return ""

    def check_forwarded(self, headers: Dict[str, Any]) -> bool:
        """Check if email was auto-forwarded"""
        # Check for X-MS-Exchange-Organization-AutoForwarded header
        return headers.get("X-MS-Exchange-Organization-AutoForwarded") == "true"

    def standardize_message(self, raw_message: Dict[str, Any]) -> Dict[str, Any]:
        """
        Standardize raw Graph API message to our format
        """
        try:
            sender = raw_message.get("from", {}).get("emailAddress", {})
            sender_email = sender.get("address", "")
            sender_name = sender.get("name", "")

            # Extract body text
            body = raw_message.get("body", {})
            body_raw = body.get("content", "")
            body_type = body.get("contentType", "Text")

            # Normalize and strip HTML if needed
            body_html = None
            body_text = body_raw or ""
            try:
                if (
                    isinstance(body_type, str)
                    and body_type.lower() == "html"
                    and body_raw
                ):
                    body_html = body_raw
                    try:
                        # Prefer BeautifulSoup if available
                        from bs4 import BeautifulSoup  # type: ignore

                        soup = BeautifulSoup(body_raw, "html.parser")
                        # Remove script/style
                        for tag in soup(["script", "style"]):
                            tag.decompose()
                        text = soup.get_text(separator=" ", strip=True)
                        # Collapse excessive whitespace
                        body_text = re.sub(r"\s+", " ", text).strip()
                    except Exception:
                        # Fallback: crude tag strip
                        body_text = re.sub(r"<[^>]+>", " ", body_raw)
                        body_text = re.sub(r"\s+", " ", body_text).strip()
            except Exception:
                # Leave body_text as-is on any unexpected error
                pass

            # Get recipients
            to_recipients = [
                r.get("emailAddress", {}).get("address", "")
                for r in raw_message.get("toRecipients", [])
            ]

            # Check if forwarded
            headers = raw_message.get("internetMessageHeaders", [])
            is_forwarded = any(
                h.get("name") == "X-MS-Exchange-Organization-AutoForwarded"
                and h.get("value") == "true"
                for h in headers
            )

            # Extract flag status if available (Graph: message.flag.flagStatus)
            flag_status = None
            try:
                flag = raw_message.get("flag") or {}
                fs = (flag.get("flagStatus") or flag.get("status") or "").lower()
                flag_status = fs or None
            except Exception:
                flag_status = None

            standardized = {
                "id": raw_message.get("id"),
                "subject": raw_message.get("subject", ""),
                "from_email": sender_email,
                "from_name": sender_name,
                "from_domain": self.extract_email_domain(sender_email),
                "to_recipients": to_recipients,
                "received_datetime": raw_message.get("receivedDateTime"),
                "body_text": body_text,
                "body_type": body_type,
                # Keep original HTML (if any) for downstream (not used in classification)
                "body_html": body_html,
                "has_attachments": raw_message.get("hasAttachments", False),
                "is_forwarded": is_forwarded,
                "conversation_id": raw_message.get("conversationId"),
                "importance": raw_message.get("importance", "normal"),
                "flag_status": flag_status,
            }

            return standardized
        except Exception as e:
            logger.error(f"Failed to standardize message: {e}")
            raise

    def create_rag_document(self, standardized_message: Dict[str, Any]) -> str:
        """
        Create a document text for RAG insertion
        """
        doc_parts = [
            f"Subject: {standardized_message['subject']}",
            f"From: {standardized_message['from_name']} <{standardized_message['from_email']}>",
            f"Domain: {standardized_message['from_domain']}",
            f"Date: {standardized_message['received_datetime']}",
            f"To: {', '.join(standardized_message['to_recipients'])}",
        ]

        if standardized_message["is_forwarded"]:
            doc_parts.append("Note: This email was auto-forwarded")

        # Only include Graph's importance if it's meaningful (not 'normal') to避免与AI优先级混淆
        try:
            imp = str(standardized_message.get("importance", "")).lower()
            if imp and imp != "normal":
                doc_parts.append(
                    f"GraphImportance: {standardized_message['importance']}"
                )
        except Exception:
            pass

        doc_parts.append(f"\nBody:\n{standardized_message['body_text']}")

        return "\n".join(doc_parts)

    def ingest_messages(self, raw_messages: List[Dict[str, Any]]) -> List[str]:
        """
        Ingest a batch of messages into EmailRAG
        Returns list of document IDs
        """
        try:
            standardized = [self.standardize_message(msg) for msg in raw_messages]
            documents = [self.create_rag_document(msg) for msg in standardized]

            # Insert into EmailRAG (LightRAG returns a track_id for async processing)
            result = self.email_rag.insert_documents(documents)
            track_id = result.get("track_id")
            if track_id:
                logger.info(
                    f"Enqueued {len(documents)} messages into EmailRAG, track_id={track_id}"
                )
                # For backward compatibility, return track_id as a single-item list
                return [track_id]
            else:
                logger.info(
                    f"Inserted request acknowledged for {len(documents)} messages into EmailRAG"
                )
                return []
        except Exception as e:
            logger.error(f"Failed to ingest messages: {e}")
            raise

    # ===== Optional: Profile Enrichment for Important/Flagged Emails =====
    def _build_profile_enrich_prompt(self) -> str:
        return (
            "You are a profile extraction assistant. Please extract long-term profile information from the email and output strict JSON:\n"
            "{\n"
            '  "profile_text": "One to two sentence summary in English, include keywords: person/org/project/task/deadline (if present)",\n'
            '  "entities": [ { "name": "Entity name", "type": "person|org|project|course|topic" } ],\n'
            '  "relations": [ { "source": "EntityA", "target": "EntityB", "relation_type": "advisor|affiliated_with|participates_in|responsible_for|related_to" } ]\n'
            "}\n"
            "Only output JSON and no additional text."
        )

    def analyze_and_update_profile(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """Best-effort analyze a single standardized message and write to ProfileRAG.

        Returns a dict summary with keys: {inserted: bool, track_id?: str}
        No-op if clients are not configured.
        """
        if not self.profile_rag or not self.llm:
            return {"inserted": False, "reason": "profile_rag_or_llm_missing"}
        try:
            # Build user message from email content
            parts = [
                f"Subject: {message.get('subject','')}",
                f"From: {message.get('from_name','')} <{message.get('from_email','')}>",
                f"Body: {str(message.get('body_text',''))[:1200]}",
            ]
            user_msg = "\n".join(parts)
            system = self._build_profile_enrich_prompt()
            resp = self.llm.generate_json_response(system, user_msg, temperature=0.2)

            # Insert profile text
            texts: List[str] = []
            if isinstance(resp, dict) and resp.get("profile_text"):
                texts.append(str(resp["profile_text"]))
            else:
                # Fallback: concise subject + from
                texts.append(
                    f"Important email summary: {message.get('subject','')} | From {message.get('from_name','')} <{message.get('from_email','')}>"
                )
            insert_result = self.profile_rag.insert_documents(texts)
            track_id = insert_result.get("track_id")

            # Upsert graph if entities/relations extracted
            ents = resp.get("entities") if isinstance(resp, dict) else None
            rels = resp.get("relations") if isinstance(resp, dict) else None
            if isinstance(ents, list) or isinstance(rels, list):
                try:
                    self.profile_rag.upsert_graph(ents or [], rels or [])
                except Exception as ge:
                    logger.warning(f"Profile graph upsert failed: {ge}")

            return {"inserted": True, "track_id": track_id}
        except Exception as e:
            logger.warning(f"Profile enrichment failed: {e}")
            return {"inserted": False, "error": str(e)}
