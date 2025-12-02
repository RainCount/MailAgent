"""
Tool Catalog for LLM Self-Orchestration
Defines available tools that the Chat Agent can use
"""

TOOL_CATALOG = [
    {
        "name": "graph.delta",
        "description": "Get incremental changes in the inbox (only while session is active). Returns a list of messageIds and a new deltaLink.",
        "args_schema": {
            "type": "object",
            "properties": {
                "folderId": {"type": "string", "description": "Folder ID, defaults to 'inbox'"},
                "deltaLink": {
                    "type": ["string", "null"],
                    "description": "A previous deltaLink used for incremental sync",
                },
            },
        },
    },
    {
        "name": "graph.get_message",
        "description": "Read a single message body (plain text) and key fields.",
        "args_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Message ID"},
                "select": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of fields to select",
                },
            },
            "required": ["id"],
        },
    },
    {
        "name": "graph.patch_categories",
        "description": "Set color categories for a message (no local table persistence).",
        "args_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "邮件ID"},
                "categories": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of category names",
                },
            },
            "required": ["id", "categories"],
        },
    },
    {
        "name": "graph.add_extension",
        "description": "Add an Open Extension to a message (e.g., priority/why/actions).",
        "args_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "邮件ID"},
                "name": {"type": "string", "description": "Extension name"},
                "data": {
                    "type": "object",
                    "description": "Extension data (a key-value object)",
                },
            },
            "required": ["id", "name", "data"],
        },
    },
    {
        "name": "graph.create_reply_and_send",
        "description": "Create a reply draft from the original message and send it, or use sendMail directly.",
        "args_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Original message ID"},
                "body": {"type": "string", "description": "Reply body"},
                "to": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "To recipients list",
                },
                "cc": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "CC recipients list",
                },
                "mode": {
                    "type": "string",
                    "enum": ["reply", "sendMail"],
                    "description": "Mode: 'reply' or 'sendMail'",
                },
            },
            "required": ["id", "body", "to", "mode"],
        },
    },
    {
        "name": "graph.calendar_view",
        "description": "Read calendar events within a time range (supports timezone offsets).",
        "args_schema": {
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "Start time (ISO 8601 string)"},
                "end": {"type": "string", "description": "End time (ISO 8601 string)"},
                "tz": {
                    "type": "string",
                    "default": "UTC",
                    "description": "Timezone, e.g., +09:00",
                },
            },
            "required": ["start", "end"],
        },
    },
    {
        "name": "graph.master_categories",
        "description": "List/create/delete master categories (color labels).",
        "args_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "create", "delete"],
                    "description": "Action: list/create/delete",
                },
                "name": {
                    "type": ["string", "null"],
                    "description": "Category name (used for create/delete)",
                },
                "id": {
                    "type": ["string", "null"],
                    "description": "Category ID (preferred when deleting)",
                },
                "color": {
                    "type": ["string", "null"],
                    "description": "Color preset for creation",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "rag.query_email",
        "description": "Search EmailRAG for similar messages/evidence snippets (graph-enhanced).",
        "args_schema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Query text"},
                "top_k": {
                    "type": "number",
                    "default": 5,
                    "description": "Number of results to return",
                },
            },
            "required": ["q"],
        },
    },
    {
        "name": "rag.query_profile",
        "description": "Search ProfileRAG for profile/preferences snippets (graph-enhanced).",
        "args_schema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Query text"},
                "top_k": {
                    "type": "number",
                    "default": 5,
                    "description": "返回结果数量",
                },
            },
            "required": ["q"],
        },
    },
    {
        "name": "rag.profile_write",
        "description": "Write a profile document into ProfileRAG.",
        "args_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Profile text content"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "rag.graph_upsert",
        "description": "Create/edit entities and relations in a LightRAG graph.",
        "args_schema": {
            "type": "object",
            "properties": {
                "entities": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "List of entities",
                },
                "relations": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "List of relations",
                },
            },
            # Either entities or relations (or both) are acceptable
        },
    },
    {
        "name": "feedback.apply",
        "description": "Apply user feedback (reclassification/priority/preferences) and update Outlook and ProfileRAG.",
        "args_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "邮件ID"},
                "categories": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "New list of categories",
                },
                "priority": {
                    "type": "string",
                    "enum": ["High", "Medium", "Low"],
                    "description": "Priority",
                },
                "need_reply": {"type": "boolean"},
                "recommended_actions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "like_topics": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Preferred topics",
                },
                "dislike_topics": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Disliked topics",
                },
                "note": {"type": "string", "description": "Note"},
            },
            "required": ["id"],
        },
    },
]
