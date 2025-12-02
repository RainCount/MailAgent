"""
Feedback Agent
Applies user feedback (manual corrections/preferences) to Outlook and ProfileRAG.
"""

from typing import Dict, Any, List, Optional
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class FeedbackAgent:
    """Apply feedback by updating Outlook (categories/extensions) and ProfileRAG.

    Contract:
    - Inputs (feedback dict):
      {
        "message_id": str,                    # required
        "categories": List[str] | None,       # optional
    "priority": str | None,               # High/Medium/Low/Uninteresting
        "need_reply": bool | None,            # optional
        "recommended_actions": List[str] | None,
        "like_topics": List[str] | None,      # user positive preference topics
        "dislike_topics": List[str] | None,   # user negative preference topics
        "note": str | None                    # free-form feedback note
      }
    - Side effects: best-effort; failures are captured in result.errors
    - Output: {outlook: {...}, profile: {...}, errors: []}
    """

    def __init__(self, graph_client, profile_rag_client):
        self.graph = graph_client
        self.profile_rag = profile_rag_client

    @staticmethod
    def _extract_domain(addr: str) -> str:
        try:
            return addr.split("@", 1)[1] if (addr and "@" in addr) else ""
        except Exception:
            return ""

    def apply(self, feedback: Dict[str, Any]) -> Dict[str, Any]:
        message_id: Optional[str] = feedback.get("message_id") or feedback.get("id")
        if not message_id:
            raise ValueError("feedback.message_id is required")

        result: Dict[str, Any] = {"outlook": {}, "profile": {}, "errors": []}

        # 1) Fetch message (for context building)
        msg = {}
        try:
            msg = self.graph.get_message(
                message_id,
                select=[
                    "id",
                    "subject",
                    "from",
                    "toRecipients",
                    "receivedDateTime",
                    "categories",
                ],
            )
        except Exception as e:
            logger.warning(f"[feedback] get_message failed: {e}")
            result["errors"].append(f"get_message_failed: {e}")

        # 2) Apply Outlook updates: categories + open extension upsert
        try:
            cats = feedback.get("categories")
            if cats:
                self.graph.patch_categories(message_id, cats)
                result["outlook"]["categories_updated"] = True
            else:
                result["outlook"]["categories_updated"] = False
        except Exception as e:
            logger.error(f"[feedback] patch_categories failed: {e}")
            result["errors"].append(f"patch_categories_failed: {e}")

        try:
            ext_data: Dict[str, Any] = {
                "user_feedback": True,
                "feedback_at": datetime.now(timezone.utc).isoformat(),
            }
            for k in ("priority", "need_reply", "recommended_actions"):
                if k in feedback and feedback.get(k) is not None:
                    ext_data[k] = feedback[k]
            # audit fields
            if feedback.get("categories"):
                ext_data["feedback_categories"] = list(feedback["categories"])  # type: ignore[index]
            if feedback.get("note"):
                ext_data["feedback_note"] = str(feedback["note"])

            self.graph.upsert_extension(message_id, "ai.mail.meta", ext_data)
            result["outlook"]["extension_upserted"] = True
        except Exception as e:
            logger.error(f"[feedback] upsert_extension failed: {e}")
            result["errors"].append(f"upsert_extension_failed: {e}")

        # 3) Build profile enrichment text + graph upserts per preferences
        try:
            subject = (msg.get("subject") if isinstance(msg, dict) else "") or ""
            from_addr = (
                ((msg.get("from") or {}).get("emailAddress") or {}).get("address")
                if isinstance(msg, dict)
                else ""
            )
            from_name = (
                ((msg.get("from") or {}).get("emailAddress") or {}).get("name")
                if isinstance(msg, dict)
                else ""
            )
            from_domain = self._extract_domain(from_addr)

            lines: List[str] = [
                "[User feedback]",
                f"Subject: {subject}",
                f"From: {from_name} <{from_addr}> Domain: {from_domain}",
            ]
            if feedback.get("categories"):
                lines.append(f"Changed categories: {', '.join(feedback['categories'])}")  # type: ignore[index]
            if feedback.get("priority"):
                lines.append(f"Set priority: {feedback['priority']}")
            if feedback.get("need_reply") is not None:
                lines.append(f"Need reply: {bool(feedback['need_reply'])}")
            if feedback.get("recommended_actions"):
                lines.append(f"Recommended actions: {', '.join(feedback['recommended_actions'])}")
            if feedback.get("like_topics"):
                lines.append(f"Liked topics: {', '.join(feedback['like_topics'])}")
            if feedback.get("dislike_topics"):
                lines.append(f"Disliked topics: {', '.join(feedback['dislike_topics'])}")
            if feedback.get("note"):
                lines.append(f"Note: {feedback['note']}")

            profile_text = "\n".join(lines)
            ins = self.profile_rag.insert_documents([profile_text])
            result["profile"]["insert_track_id"] = ins.get("track_id")

            # Entities/relations upsert
            entities: List[Dict[str, Any]] = []
            relations: List[Dict[str, Any]] = []

            # Domain entity
            if from_domain:
                entities.append({"name": from_domain, "type": "domain"})

            # Topics
            like_topics = feedback.get("like_topics") or []
            dislike_topics = feedback.get("dislike_topics") or []
            for t in like_topics:
                if t:
                    entities.append({"name": str(t), "type": "topic"})
                    relations.append(
                        {"source": "User", "target": str(t), "relation_type": "likes"}
                    )
            for t in dislike_topics:
                if t:
                    entities.append({"name": str(t), "type": "topic"})
                    relations.append(
                        {
                            "source": "User",
                            "target": str(t),
                            "relation_type": "dislikes",
                        }
                    )

            # Optional: relate domain to liked topics (signal)
            for t in like_topics:
                if from_domain and t:
                    relations.append(
                        {
                            "source": from_domain,
                            "target": str(t),
                            "relation_type": "sends_related_to",
                        }
                    )

            if entities or relations:
                up = self.profile_rag.upsert_graph(entities, relations)
                result["profile"]["graph_upsert"] = up
        except Exception as e:
            logger.warning(f"[feedback] profile update failed: {e}")
            result["errors"].append(f"profile_update_failed: {e}")

        return result
