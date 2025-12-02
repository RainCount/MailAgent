"""
Classifier Agent
Uses ProfileRAG + EmailRAG + LLM to classify emails
"""

import logging
import json
from typing import Dict, List, Any

logger = logging.getLogger(__name__)


class ClassifierAgent:
    """Classifies emails based on profile and context"""

    def __init__(
        self,
        email_rag_client,
        profile_rag_client,
        llm_client,
        categories: List[str] | None = None,
        synonyms: Dict[str, str] | None = None,
    ):
        self.email_rag = email_rag_client
        self.profile_rag = profile_rag_client
        self.llm = llm_client
        # Configurable taxonomy
        self.categories = categories or [
            "Academic",
            "Course",
            "Administrative",
            "Association",
            "Promotion",
            "Task",
            "Notification",
            "Lecture",
            "Event",
        ]
        # Map normalized(lower/strip) -> canonical
        self.synonyms = {}
        for k, v in (synonyms or {}).items():
            self.synonyms[str(k).strip().lower()] = v
        # Circuit breaker for EmailRAG
        import threading

        self._rag_fail_streak = 0
        self._rag_circuit_until = 0.0
        self._rag_lock = threading.Lock()

    def classify_email(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Classify a single email
        Returns: {categories: [], priority: str, need_reply: bool, recommended_actions: [], reason: str}
        """
        try:
            # Retrieve contexts then classify
            profile_context, email_context = self.retrieve_contexts(email_data)
            return self.classify_with_contexts(
                email_data, profile_context, email_context
            )
        except Exception as e:
            logger.error(f"Failed to classify email: {e}")
            # Return default classification on error
            return {
                "categories": ["Uncategorized"],
                # Fallback to conservative "Uninteresting" when classification fails
                "priority": "Uninteresting",
                "need_reply": False,
                "recommended_actions": [],
                "reason": f"Classification failed: {str(e)}",
            }

    def _build_classification_prompt(self) -> str:
        """Build system prompt for classification with dynamic categories."""
        cats = ", ".join(self.categories)
        return (
            "You are a professional email classification assistant. Based on the user's profile, historical emails and the current email content, classify the email.\n\n"
            "Output must be valid JSON and include the following fields:\n"
            "{\n"
            '  "categories": ["..."],  // multiple choices allowed, candidate set: ' + cats + "\n"
            '  "priority": "High",  // High/Medium/Low/Uninteresting\n'
            '  "need_reply": true,\n'
            '  "recommended_actions": ["..."],\n'
            '  "reason": "Short explanation for the classification (source, topic, whether it is a DDL or needs reply, etc.)"\n'
            "}\n\n"
            "Classification hints:\n"
            "- If the subject/body contains lecture/seminar/colloquium/academic lecture/report/forum/workshop, prefer including \"Lecture\".\n"
            "- If it contains campus talk/share session/roadshow/career talk/association/recruitment/competition/event, prefer including \"Event\".\n"
            "- Multiple selections are allowed; choose the closest category when unsure.\n\n"
            "Priority rules:\n"
            "- High: Urgent or immediately actionable messages (from important contacts, clear DDL/meetings/needs-reply or directly related to the user's personal affairs).\n"
            "- Medium: Related to the user with an interest shown in their profile or historical interactions but not urgent (e.g., repeated opens or marked interest).\n"
            "- Low: Academic lectures, series seminars, general announcements or institutional notices—if the profile/history does not show interest, classify as Low rather than Medium.\n"
            "- Uninteresting: Clearly marketing, ads, mass sends, or totally unrelated to the user's profile; these typically require no action.\n\n"
            "Key rules (follow to reduce false positives):\n"
            "1) Prioritize personalization: Only promote academic/event emails to Medium/High if the profile or historical emails show repeated opens, clicks or explicit interest; otherwise, default to Low for mass lecture/meeting notices.\n"
            "2) For periodic/institutional series (lecture series, routine seminars, center pushes), default to Low unless the context shows the user has participated or subscribed.\n"
            "3) For ambiguous/borderline cases, opt for more conservative labels (Low or Uninteresting) instead of Medium.\n"
            "In borderline cases, do not default to Medium. Always use profile and historical interactions to promote priority.\n\n"
            "Always output valid JSON with no additional text."
        )

    def _normalize_categories(self, cats: List[str]) -> List[str]:
        out: List[str] = []
        seen = set()
        allowed = set(self.categories)
        for c in cats or []:
            if not c:
                continue
            raw = str(c).strip()
            key = raw.lower()
            canon = self.synonyms.get(key, raw)
            # simple unify variants like 空格差异
            if canon in allowed and canon not in seen:
                out.append(canon)
                seen.add(canon)
            else:
                # try loose match to known category names by containment
                for a in allowed:
                    if key in a.lower() or a.lower() in key:
                        if a not in seen:
                            out.append(a)
                            seen.add(a)
                        break
        # Fallback if empty
        if not out:
            out = [self.categories[0]]  # default to first category
        return out

    def _build_user_message(
        self, email_data: Dict[str, Any], profile_ctx: Dict, email_ctx: Dict
    ) -> str:
        """Build user message with email data and context"""
        parts = [
            "# Current email",
            f"Subject: {email_data.get('subject', '')}",
            f"From: {email_data.get('from_name', '')} <{email_data.get('from_email', '')}>",
            f"From domain: {email_data.get('from_domain', '')}",
            f"Importance: {email_data.get('importance', 'normal')}",
            f"Body excerpt: {email_data.get('body_text', '')[:800]}",
            "",
            "# Profile context",
        ]

        # Add profile context
        if profile_ctx.get("response"):
            parts.append(str(profile_ctx.get("response", "")[:500]))
        else:
            parts.append("No profile info available")

        parts.append("")
        parts.append("# Similar historical emails")

        # Add email context
        if email_ctx.get("response"):
            parts.append(str(email_ctx.get("response", "")[:500]))
        else:
            parts.append("No historical emails")

        return "\n".join(parts)

    def retrieve_contexts(
        self, email_data: Dict[str, Any], skip_email_ctx: bool = False
    ) -> tuple[Dict, Dict]:
        """Retrieve ProfileRAG and EmailRAG contexts with safeguards.

        skip_email_ctx=True will skip querying EmailRAG (used when ingestion just enqueued and indexing pending).
        """
        query_text = f"{email_data.get('subject', '')} {email_data.get('from_domain', '')} {email_data.get('body_text', '')[:500]}"
        profile_query_text = f"Based on the following email, check whether it is relevant to the user's interests: {email_data.get('subject', '')} {email_data.get('from_domain', '')} {email_data.get('body_text', '')[:500]}"
        profile_context: Dict[str, Any] = {}
        email_context: Dict[str, Any] = {}
        try:
            profile_context = self.profile_rag.query(profile_query_text, mode="hybrid", top_k=3)
        except Exception as e:
            logger.error(f"Failed to query ProfileRAG: {e}")
            profile_context = {}
        # EmailRAG with small jitter and circuit breaker
        if not skip_email_ctx:
            import time, random

            now = time.time()
            with self._rag_lock:
                circuit_open = now < self._rag_circuit_until
            if not circuit_open:
                try:
                    time.sleep(random.uniform(0, 0.2))
                    email_context = self.email_rag.query(
                        query_text, mode="hybrid", top_k=5
                    )
                    with self._rag_lock:
                        self._rag_fail_streak = 0
                except Exception as e:
                    logger.error(f"Failed to query EmailRAG: {e}")
                    email_context = {}
                    with self._rag_lock:
                        self._rag_fail_streak += 1
                        if self._rag_fail_streak >= 3:
                            # Open circuit for 60s
                            self._rag_circuit_until = time.time() + 60
                            logger.warning(
                                "[classify] EmailRAG circuit opened for 60s due to repeated failures"
                            )
            else:
                logger.info("[classify] EmailRAG circuit open; skipping email context")
        return profile_context, email_context

    def classify_with_contexts(
        self, email_data: Dict[str, Any], profile_context: Dict, email_context: Dict
    ) -> Dict[str, Any]:
        """Run LLM classification given pre-fetched contexts."""
        try:
            system_prompt = self._build_classification_prompt()
            user_message = self._build_user_message(
                email_data, profile_context, email_context
            )
            response = self.llm.generate_json_response(
                system_prompt, user_message, temperature=0.3
            )
            # Normalize categories to configured taxonomy
            try:
                if isinstance(response, dict) and isinstance(
                    response.get("categories"), list
                ):
                    response["categories"] = self._normalize_categories(
                        response.get("categories", [])
                    )
            except Exception:
                pass
            return response
        except Exception as e:
            logger.error(f"Failed to classify with contexts: {e}")
            return {
                "categories": ["Uncategorized"],
                "priority": "Uninteresting",
                "need_reply": False,
                "recommended_actions": [],
                "reason": f"Classification failed: {str(e)}",
            }

    def batch_classify(
        self,
        emails: List[Dict[str, Any]],
        rag_workers: int = 2,
        llm_workers: int = 2,
        progress_every: int = 5,
        skip_email_rag: bool = False,
    ) -> List[Dict[str, Any]]:
        """Classify multiple emails with bounded concurrency.

        - LightRAG concurrency is limited (rag_workers)
        - LLM concurrency can be higher (llm_workers)
        - Progress logs every `progress_every` items
        """
        import time
        from concurrent.futures import ThreadPoolExecutor, as_completed

        n = len(emails)
        t0 = time.time()

        # Phase A: fetch contexts with small concurrency
        contexts: Dict[int, tuple[Dict, Dict]] = {}
        errors = 0
        with ThreadPoolExecutor(max_workers=max(1, rag_workers)) as ex:
            future_map = {
                ex.submit(self.retrieve_contexts, email, skip_email_rag): idx
                for idx, email in enumerate(emails)
            }
            completed = 0
            for fut in as_completed(future_map):
                idx = future_map[fut]
                try:
                    contexts[idx] = fut.result()
                except Exception as e:
                    logger.error(f"[classify] context fetch failed idx={idx}: {e}")
                    contexts[idx] = ({}, {})
                    errors += 1
                completed += 1
                if completed % progress_every == 0 or completed == n:
                    elapsed = int((time.time() - t0) * 1000)
                    logger.info(
                        f"[classify] contexts {completed}/{n} elapsed={elapsed} ms errors={errors}"
                    )

        # Phase B: run LLM classification with larger concurrency
        results: List[Dict[str, Any]] = [None] * n  # type: ignore
        t1 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, llm_workers)) as ex:
            future_map = {}
            for idx, email in enumerate(emails):
                profile_ctx, email_ctx = contexts.get(idx, ({}, {}))
                future = ex.submit(
                    self.classify_with_contexts, email, profile_ctx, email_ctx
                )
                future_map[future] = idx

            completed = 0
            for fut in as_completed(future_map):
                idx = future_map[fut]
                try:
                    cls = fut.result()
                except Exception as e:
                    logger.error(f"[classify] llm classify failed idx={idx}: {e}")
                    cls = {
                        "categories": ["Uncategorized"],
                        # Conservative fallback when individual classification fails
                        "priority": "Uninteresting",
                        "need_reply": False,
                        "recommended_actions": [],
                        "reason": f"Classification failed: {str(e)}",
                    }
                results[idx] = {**emails[idx], "classification": cls}
                completed += 1
                if completed % progress_every == 0 or completed == n:
                    elapsed = int((time.time() - t1) * 1000)
                    logger.info(f"[classify] llm {completed}/{n} elapsed={elapsed} ms")

        total_elapsed = int((time.time() - t0) * 1000)
        logger.info(f"[classify] done {n}/{n} total_elapsed={total_elapsed} ms")
        return results
