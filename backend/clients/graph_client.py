"""
Microsoft Graph API Client
Enhanced client for email operations, categories, extensions, and calendar
with robust retries and sane timeouts.
"""

import requests
from requests.adapters import HTTPAdapter
from typing import Dict, List, Any, Optional, Tuple, Callable
import logging

try:
    from urllib3.util.retry import Retry  # type: ignore
except Exception:  # pragma: no cover - older requests vendor path fallback
    from requests.packages.urllib3.util.retry import Retry  # type: ignore

logger = logging.getLogger(__name__)


class GraphClient:
    """Enhanced Microsoft Graph API client"""

    def __init__(
        self,
        access_token: str,
        timeout: Optional[Tuple[int, int]] = None,
        max_retries: int = 3,
        token_provider: Optional[Callable[[], str]] = None,
    ):
        self.access_token = access_token
        self.base_url = "https://graph.microsoft.com/v1.0"
        self.headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        # Optional callback to fetch a fresh token when needed (e.g., on 401)
        self._token_provider = token_provider
        # Default (connect_timeout, read_timeout)
        self.timeout: Tuple[int, int] = timeout or (10, 60)

        # Shared session with retries & backoff for transient network issues
        self.session = requests.Session()
        retry = Retry(
            total=max_retries,
            connect=max_retries,
            read=max_retries,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST", "PATCH"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _request(self, method: str, url: str, **kwargs):
        """Wrapper around session.request with default headers & timeouts.

        If a 401 Unauthorized is returned and a token_provider is available,
        refresh the token once and retry the request.
        """
        headers = kwargs.pop("headers", {})
        merged_headers = {**self.headers, **headers}
        timeout = kwargs.pop("timeout", self.timeout)
        resp = self.session.request(
            method, url, headers=merged_headers, timeout=timeout, **kwargs
        )
        if resp.status_code == 401 and self._token_provider is not None:
            # Try refresh token and retry once
            try:
                new_token = self._token_provider()
                if new_token and new_token != self.access_token:
                    self.access_token = new_token
                    self.headers["Authorization"] = f"Bearer {new_token}"
                # Merge again in case caller provided custom headers
                merged_headers = {**self.headers, **headers}
                resp = self.session.request(
                    method, url, headers=merged_headers, timeout=timeout, **kwargs
                )
            except Exception as re:
                logger.warning(f"Token refresh failed on 401: {re}")
        resp.raise_for_status()
        return resp

    @staticmethod
    def _err_text(ex: Exception) -> str:
        try:
            import requests as _rq  # local alias

            if (
                isinstance(ex, _rq.HTTPError)
                and getattr(ex, "response", None) is not None
            ):
                txt = ex.response.text or ""
                return txt[:500]
        except Exception:
            pass
        return ""

    def get_messages_delta(
        self, folder_id: str = "inbox", delta_link: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Get incremental changes in messages
        GET /me/mailFolders/{id}/messages/delta
        """
        try:
            if delta_link:
                # delta_link can itself be a full @odata.nextLink / deltaLink URL
                response = self._request("GET", delta_link)
            else:
                url = f"{self.base_url}/me/mailFolders/{folder_id}/messages/delta"
                response = self._request("GET", url)

            return response.json()
        except Exception as e:
            logger.error(f"Failed to get messages delta: {e}")
            raise

    def get_message(
        self, message_id: str, select: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Get single message with optional field selection
        GET /me/messages/{id}
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}"
            if select:
                url += f"?$select={','.join(select)}"

            response = self._request("GET", url)
            return response.json()
        except Exception as e:
            logger.error(f"Failed to get message: {e}")
            raise

    def patch_categories(
        self, message_id: str, categories: List[str]
    ) -> Dict[str, Any]:
        """
        Update message categories
        PATCH /me/messages/{id}
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}"
            payload = {"categories": categories}
            response = self._request("PATCH", url, json=payload)
            return response.json()
        except Exception as e:
            logger.error(f"Failed to patch categories: {e}")
            raise

    def set_read_state(self, message_id: str, is_read: bool = True) -> Dict[str, Any]:
        """
        Set message read/unread state
        PATCH /me/messages/{id} with {"isRead": true|false}
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}"
            payload = {"isRead": bool(is_read)}
            response = self._request("PATCH", url, json=payload)
            try:
                return response.json()
            except Exception:
                return {}
        except Exception as e:
            logger.error(f"Failed to set read state: {e}")
            raise

    def add_extension(
        self, message_id: str, extension_name: str, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Add open extension to message
        POST /me/messages/{id}/extensions
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}/extensions"
            payload = {
                "@odata.type": "microsoft.graph.openTypeExtension",
                "extensionName": extension_name,
                **data,
            }
            response = self._request("POST", url, json=payload)
            return response.json()
        except Exception as e:
            detail = self._err_text(e)
            if detail:
                logger.error(f"Failed to add extension: {e} | detail={detail}")
            else:
                logger.error(f"Failed to add extension: {e}")
            raise

    def get_extension(
        self, message_id: str, extension_name: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get a specific open extension by id (equals extensionName for openTypeExtension)
        GET /me/messages/{id}/extensions/{extensionId}
        Returns dict if exists, None if 404
        """
        try:
            url = (
                f"{self.base_url}/me/messages/{message_id}/extensions/{extension_name}"
            )
            resp = self._request("GET", url)
            # Some tenants may return 200 with payload, or 204; handle json parsing safely
            try:
                return resp.json()
            except Exception:
                return {}
        except requests.HTTPError as he:  # type: ignore[attr-defined]
            status = (
                getattr(he.response, "status_code", None)
                if hasattr(he, "response")
                else None
            )
            if status == 404:
                return None
            logger.error(
                f"Failed to get extension '{extension_name}' for message {message_id}: {he}"
            )
            raise
        except Exception as e:
            logger.error(
                f"Failed to get extension '{extension_name}' for message {message_id}: {e}"
            )
            raise

    def update_extension(
        self, message_id: str, extension_name: str, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Update an existing open extension by id
        PATCH /me/messages/{id}/extensions/{extensionId}
        """
        try:
            url = (
                f"{self.base_url}/me/messages/{message_id}/extensions/{extension_name}"
            )
            # Ensure Graph treats this as openTypeExtension when updating arbitrary fields
            payload = {"@odata.type": "microsoft.graph.openTypeExtension", **data}
            resp = self._request("PATCH", url, json=payload)
            try:
                return resp.json()
            except Exception:
                return {}
        except Exception as e:
            detail = self._err_text(e)
            if detail:
                logger.error(
                    f"Failed to update extension '{extension_name}' for message {message_id}: {e} | detail={detail}"
                )
            else:
                logger.error(
                    f"Failed to update extension '{extension_name}' for message {message_id}: {e}"
                )
            raise

    def upsert_extension(
        self, message_id: str, extension_name: str, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Upsert an open extension: try PATCH, if not exists then POST add.
        """
        try:
            existing = None
            try:
                existing = self.get_extension(message_id, extension_name)
            except Exception:
                existing = None

            if existing is None or existing == {}:
                # Prefer POST add when extension doesn't exist or unknown
                return self.add_extension(message_id, extension_name, data)

            # Try update first; on 404/400 fallback to add
            try:
                return self.update_extension(message_id, extension_name, data)
            except Exception as ue:
                detail = self._err_text(ue)
                # Fallback only for typical not-found/bad-request scenarios
                try:
                    return self.add_extension(message_id, extension_name, data)
                except Exception:
                    # Re-raise original update error if add also fails
                    raise ue
        except Exception as e:
            detail = self._err_text(e)
            if detail:
                logger.error(
                    f"Failed to upsert extension '{extension_name}' for message {message_id}: {e} | detail={detail}"
                )
            else:
                logger.error(
                    f"Failed to upsert extension '{extension_name}' for message {message_id}: {e}"
                )
            raise

    def create_reply_draft(
        self, message_id: str, comment: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Create reply draft
        POST /me/messages/{id}/createReply
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}/createReply"
            payload = {}
            if comment:
                payload["comment"] = comment

            response = self._request("POST", url, json=payload)
            return response.json()
        except Exception as e:
            logger.error(f"Failed to create reply draft: {e}")
            raise

    def send_mail(
        self,
        to_recipients: List[str],
        subject: str,
        body: str,
        cc_recipients: Optional[List[str]] = None,
        save_to_sent_items: bool = True,
    ) -> None:
        """
        Send email directly
        POST /me/sendMail
        """
        try:
            url = f"{self.base_url}/me/sendMail"
            payload = {
                "message": {
                    "subject": subject,
                    "body": {"contentType": "Text", "content": body},
                    "toRecipients": [
                        {"emailAddress": {"address": addr}} for addr in to_recipients
                    ],
                },
                "saveToSentItems": save_to_sent_items,
            }

            if cc_recipients:
                payload["message"]["ccRecipients"] = [
                    {"emailAddress": {"address": addr}} for addr in cc_recipients
                ]

            _ = self._request("POST", url, json=payload)
        except Exception as e:
            logger.error(f"Failed to send mail: {e}")
            raise

    def get_calendar_view(
        self, start: str, end: str, timezone: str = "UTC"
    ) -> List[Dict[str, Any]]:
        """
        Get calendar events in time range
        GET /me/calendarView
        """
        try:
            url = f"{self.base_url}/me/calendarView"
            params = {"startDateTime": start, "endDateTime": end}
            headers = {"Prefer": f'outlook.timezone="{timezone}"'}

            response = self._request("GET", url, headers=headers, params=params)
            return response.json().get("value", [])
        except Exception as e:
            logger.error(f"Failed to get calendar view: {e}")
            raise

    def list_master_categories(self) -> List[Dict[str, Any]]:
        """
        List all master categories
        GET /me/outlook/masterCategories
        """
        try:
            url = f"{self.base_url}/me/outlook/masterCategories"
            response = self._request("GET", url)
            return response.json().get("value", [])
        except Exception as e:
            logger.error(f"Failed to list master categories: {e}")
            raise

    def create_master_category(
        self, name: str, color: str = "preset0"
    ) -> Dict[str, Any]:
        """
        Create a new master category
        POST /me/outlook/masterCategories
        """
        try:
            url = f"{self.base_url}/me/outlook/masterCategories"
            payload = {"displayName": name, "color": color}
            response = self._request("POST", url, json=payload)
            return response.json()
        except Exception as e:
            logger.error(f"Failed to create master category: {e}")
            raise

    def delete_master_category(self, category_id: str) -> None:
        """
        Delete a master category by id
        DELETE /me/outlook/masterCategories/{id}
        """
        try:
            url = f"{self.base_url}/me/outlook/masterCategories/{category_id}"
            resp = self._request("DELETE", url)
            # Graph returns 204 No Content on success
            if resp.status_code in (200, 204):
                logger.info(f"Deleted master category id={category_id}")
                return
            else:
                logger.warning(
                    f"Unexpected status deleting master category {category_id}: {resp.status_code} {resp.text[:200]}"
                )
                resp.raise_for_status()
        except Exception as e:
            logger.error(f"Failed to delete master category '{category_id}': {e}")
            raise

    def find_master_category_id_by_name(self, name: str) -> Optional[str]:
        """Find a master category id by its displayName."""
        try:
            cats = self.list_master_categories()
            for c in cats:
                if (c.get("displayName") or c.get("name")) == name:
                    return c.get("id")
            return None
        except Exception as e:
            logger.error(f"Failed to find master category by name '{name}': {e}")
            raise

    def move_message(
        self, message_id: str, destination_folder_id: str
    ) -> Dict[str, Any]:
        """
        Move message to another folder
        POST /me/messages/{id}/move
        """
        try:
            url = f"{self.base_url}/me/messages/{message_id}/move"
            payload = {"destinationId": destination_folder_id}
            response = self._request("POST", url, json=payload)
            return response.json()
        except Exception as e:
            logger.error(f"Failed to move message: {e}")
            raise

    def get_folder_messages(
        self, folder_id: str, top: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Get messages from a specific folder
        GET /me/mailFolders/{id}/messages
        """
        try:
            url = f"{self.base_url}/me/mailFolders/{folder_id}/messages"
            params = {"$top": top}
            response = self._request("GET", url, params=params)
            return response.json().get("value", [])
        except Exception as e:
            logger.error(f"Failed to get folder messages: {e}")
            raise

    def move_junk_to_inbox(self) -> Dict[str, Any]:
        """
        Move all emails from JunkEmail folder to Inbox
        This helps with school emails that are auto-forwarded to personal Outlook
        and incorrectly marked as junk
        """
        try:
            # Get messages from junk folder
            junk_messages = self.get_folder_messages("junkemail", top=100)

            moved_count = 0
            errors = []

            for message in junk_messages:
                try:
                    message_id = message.get("id")
                    if message_id:
                        self.move_message(message_id, "inbox")
                        moved_count += 1
                        logger.info(f"Moved message {message_id} from junk to inbox")
                except Exception as e:
                    error_msg = f"Failed to move message {message.get('id')}: {str(e)}"
                    logger.error(error_msg)
                    errors.append(error_msg)

            return {
                "moved_count": moved_count,
                "total_found": len(junk_messages),
                "errors": errors,
            }
        except Exception as e:
            logger.error(f"Failed to move junk emails: {e}")
            raise
