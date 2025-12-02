"""
Persister Agent
Writes classification results back to Outlook (categories, extensions)
"""

import logging
from typing import Dict, List, Any

logger = logging.getLogger(__name__)


class PersisterAgent:
    """Persists classification results to Outlook"""

    def __init__(self, graph_client):
        self.graph = graph_client
        # cache master categories to reduce repeated list calls
        self._cached_master_names: set[str] | None = None

    def _ensure_categories_exist(self, names: List[str]) -> None:
        """Ensure the given category names exist as master categories (best-effort)."""
        try:
            if self._cached_master_names is None:
                existing = self.graph.list_master_categories()
                self._cached_master_names = {
                    str(cat.get("displayName")) for cat in existing
                }
            to_create = [
                n for n in (names or []) if n and n not in self._cached_master_names
            ]
            if not to_create:
                return
            # Assign preset colors cyclically (reuse logic)
            color_presets = [
                "preset0",
                "preset1",
                "preset2",
                "preset3",
                "preset4",
                "preset5",
            ]
            created = 0
            for idx, nm in enumerate(to_create):
                try:
                    color = color_presets[(idx) % len(color_presets)]
                    self.graph.create_master_category(nm, color)
                    self._cached_master_names.add(nm)
                    created += 1
                except Exception:
                    # do not block persistence on category creation issues
                    pass
            if created:
                logger.info(f"Ensured {created} master categories: {to_create}")
        except Exception:
            # best-effort only
            pass

    def persist_classification(
        self, message_id: str, classification: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Persist classification results to Outlook
        - Updates categories
        - Adds open extension with metadata
        """
        result = {"categories_updated": False, "extension_added": False, "errors": []}

        try:
            # Update categories
            categories = classification.get("categories", [])
            if categories:
                # Make sure categories exist in master list (best-effort)
                try:
                    self._ensure_categories_exist([str(c) for c in categories])
                except Exception:
                    pass
                self.graph.patch_categories(message_id, categories)
                result["categories_updated"] = True
                logger.info(f"Updated categories for message {message_id}")
        except Exception as e:
            logger.error(f"Failed to update categories: {e}")
            result["errors"].append(f"Categories update failed: {str(e)}")

        try:
            # Upsert extension with metadata and a classified flag
            extension_data = {
                # Use a conservative default when priority is missing
                "priority": classification.get("priority", "Uninteresting"),
                "need_reply": classification.get("need_reply", False),
                "recommended_actions": classification.get("recommended_actions", []),
                "reason": classification.get("reason", ""),
                "classified": True,
            }

            self.graph.upsert_extension(message_id, "ai.mail.meta", extension_data)
            result["extension_added"] = True
            logger.info(f"Upserted extension to message {message_id}")
        except Exception as e:
            logger.error(f"Failed to upsert extension: {e}")
            result["errors"].append(f"Extension upsert failed: {str(e)}")

        return result

    def batch_persist(
        self, classified_emails: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Persist classification results for multiple emails
        """
        results = []
        for email in classified_emails:
            message_id = email.get("id")
            classification = email.get("classification", {})

            if not message_id or not classification:
                continue

            persist_result = self.persist_classification(message_id, classification)
            results.append({"message_id": message_id, "persist_result": persist_result})

        return results

    def mark_ingested(self, message_id: str, track_id: str | None = None) -> None:
        """
        Mark a message as ingested into EmailRAG to avoid duplicate insertion on re-sync.
        Stores flags in open extension 'ai.mail.meta'.
        """
        try:
            data = {"rag_inserted": True}
            if track_id:
                data["rag_track_id"] = track_id
            self.graph.upsert_extension(message_id, "ai.mail.meta", data)
        except Exception as e:
            logger.warning(f"Failed to mark ingested for {message_id}: {e}")

    def ensure_master_categories(self, categories: List[str]) -> Dict[str, Any]:
        """
        Ensure master categories exist, create if not
        """
        try:
            existing = self.graph.list_master_categories()
            existing_names = {cat["displayName"] for cat in existing}

            created = []
            for category in categories:
                if category not in existing_names:
                    # Assign preset colors cyclically
                    color_presets = [
                        "preset0",
                        "preset1",
                        "preset2",
                        "preset3",
                        "preset4",
                        "preset5",
                    ]
                    color = color_presets[len(created) % len(color_presets)]
                    self.graph.create_master_category(category, color)
                    created.append(category)
                    logger.info(f"Created master category: {category}")

            return {"existing": list(existing_names), "created": created}
        except Exception as e:
            logger.error(f"Failed to ensure master categories: {e}")
            raise
