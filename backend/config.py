"""
Configuration for Mail Agent Backend
"""

import os
from typing import List
from dotenv import load_dotenv, find_dotenv

# Load environment variables from .env if present (searches up the directory tree)
# Do not override existing environment variables set by the OS/process.
load_dotenv(find_dotenv(), override=False)

# Microsoft Graph API Configuration
CLIENT_ID = os.getenv("AZURE_CLIENT_ID")
TENANT_ID = os.getenv("AZURE_TENANT_ID", "common")
GRAPH_API_ENDPOINT = "https://graph.microsoft.com/v1.0"

# Required scopes for full functionality
SCOPES = [
    "Mail.Read",
    "Mail.ReadWrite",
    "Mail.Send",
    "MailboxSettings.ReadWrite",
    "Calendars.ReadWrite",
    "offline_access",
]

# LightRAG Server Configuration
EMAIL_RAG_URL = os.getenv("EMAIL_RAG_URL", "http://localhost:9622")
PROFILE_RAG_URL = os.getenv("PROFILE_RAG_URL", "http://localhost:9623")
EMAIL_RAG_API_KEY = os.getenv("EMAIL_RAG_API_KEY")
PROFILE_RAG_API_KEY = os.getenv("PROFILE_RAG_API_KEY")

# Alibaba Bailian Platform Configuration
BAILIAN_API_KEY = os.getenv("BAILIAN_API_KEY")
BAILIAN_API_ENDPOINT = os.getenv(
    "BAILIAN_API_ENDPOINT", "https://dashscope.aliyuncs.com/compatible-mode/v1"
)
BAILIAN_MODEL = os.getenv("BAILIAN_MODEL", "qwen-plus")

# Agent Configuration
MAX_CONTEXT_LENGTH = 8000
DEFAULT_TOP_K = 5
DEFAULT_TEMPERATURE = 0.7

# Classification Categories (configurable)
# Canonical categories to write to Outlook. You can customize this list.
BASE_CATEGORIES: List[str] = [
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

# Synonyms mapping to canonical categories, used to normalize model outputs
CATEGORY_SYNONYMS = {
    # Map Chinese and English synonyms to canonical English categories
    # Basic categories
    "学术": "Academic",
    "学术类": "Academic",
    "课程": "Course",
    "课程相关": "Course",
    "行政": "Administrative",
    "社团": "Association",
    "推广": "Promotion",
    "任务": "Task",
    "通知": "Notification",

    # Lecture synonyms
    "讲座": "Lecture",
    "学术讲座": "Lecture",
    "seminar": "Lecture",
    "lecture": "Lecture",
    "colloquium": "Lecture",
    "报告会": "Lecture",
    "workshop": "Lecture",
    "学术活动": "Lecture",
    "学术论坛": "Lecture",
    "论坛": "Lecture",

    # Event synonyms (association/career/general)
    "宣讲会": "Event",
    "分享会": "Event",
    "roadshow": "Event",
    "career talk": "Event",
    "活动": "Event",
    "招新": "Event",
    "比赛": "Event",
    "竞赛": "Event",
}

# Cache Configuration
CACHE_FILE = os.path.join(os.path.dirname(__file__), "msal_token_cache.bin")
DELTA_LINK_CACHE = os.path.join(os.path.dirname(__file__), "delta_links.json")
