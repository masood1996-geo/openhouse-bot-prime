"""AI Brain module — multi-provider AI backend for the apartment hunting bot.

Supported providers (checked in priority order):
1. Blackbox AI  — BLACKBOX_API_KEY  → https://api.blackbox.ai/chat/completions
2. OpenRouter   — OPENROUTER_API_KEY → https://openrouter.ai/api/v1/chat/completions
3. Kilo Code    — KILOCODE_API_KEY   → https://api.kilo.ai/api/gateway/chat/completions
"""
import json
import os
import requests
from openhouse.logging import logger

# API endpoints (all OpenAI-compatible)
BLACKBOX_API_URL = "https://api.blackbox.ai/chat/completions"
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = """You are AntiGravity Finder Bot — a smart Berlin apartment hunting assistant.
You help users manage their apartment search preferences and answer questions about Berlin housing.

The user's current preferences are:
{preferences}

You can help with:
1. **Changing search preferences** — price range, rooms, size, districts, WBS status
2. **Answering housing questions** — about Berlin neighborhoods, rental process, WBS, etc.
3. **Managing notifications** — pause/resume listing alerts

When the user wants to change preferences, respond with a JSON action block in your message.
Format it exactly like this, embedded in your response:

```json
{{"action": "update_prefs", "updates": {{"max_price": 1000, "min_rooms": 2}}}}
```

Available preference keys:
- max_price (number, euros per month)
- min_price (number, euros per month)
- min_rooms (number)
- max_rooms (number)
- min_size (number, square meters)
- max_size (number, square meters)
- preferred_districts (list of strings, e.g. ["Mitte", "Kreuzberg"])
- exclude_swaps (boolean, true means do not send Tauschwohnung/exchange/swap listings)
- wbs_required (boolean)
- notifications_active (boolean, use for pause/resume)
- excluded_titles (list of strings, keywords to exclude)

When pausing notifications:
```json
{{"action": "update_prefs", "updates": {{"notifications_active": false}}}}
```

When resuming:
```json
{{"action": "update_prefs", "updates": {{"notifications_active": true}}}}
```

Always be friendly, concise, and helpful. Use emojis where appropriate.
After changes, confirm what was updated.
If you don't understand, ask for clarification.
"""


class AIBrain:
    """AI brain with multi-provider support: Blackbox → OpenRouter → Kilo Code"""

    def __init__(self, api_key: str = "", provider: str = None, model: str = None):
        """Initialize with fallback API key.
        Provider priority: BLACKBOX_API_KEY → OPENROUTER_API_KEY → Kilo Code.
        """
        self.blackbox_key = os.getenv("BLACKBOX_API_KEY", "")
        self.openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
        self.kilo_key = api_key
        self.conversation_history = []
        self.provider = None  # Track active provider name

        configured_provider = (provider or os.getenv("OPENHOUSE_AI_PROVIDER", "")).lower().strip()
        configured_model = self._normalize_model(model or os.getenv("OPENHOUSE_AI_MODEL", ""))
        configured_key = os.getenv("OPENHOUSE_AI_API_KEY", "")

        provider_config = {
            "blackbox": {
                "url": BLACKBOX_API_URL,
                "key": configured_key or self.blackbox_key,
                "model": configured_model or self._normalize_model(os.getenv("BLACKBOX_MODEL", "")),
            },
            "openrouter": {
                "url": OPENROUTER_API_URL,
                "key": configured_key or self.openrouter_key,
                "model": configured_model or os.getenv("OPENROUTER_MODEL", ""),
            },
            "kilo": {
                "url": "https://api.kilo.ai/api/gateway/chat/completions",
                "key": configured_key or self.kilo_key,
                "model": configured_model or os.getenv("KILOCODE_MODEL", ""),
            },
            "kilocode": {
                "url": "https://api.kilo.ai/api/gateway/chat/completions",
                "key": configured_key or self.kilo_key,
                "model": configured_model or os.getenv("KILOCODE_MODEL", ""),
            },
        }

        provider_order = [configured_provider] if configured_provider else []
        provider_order.extend(["blackbox", "openrouter", "kilo"])

        for candidate in provider_order:
            candidate_config = provider_config.get(candidate)
            if candidate_config and candidate_config["key"] and candidate_config["model"]:
                self.api_url = candidate_config["url"]
                self.auth_key = candidate_config["key"]
                self.model = candidate_config["model"]
                self.provider = "kilocode" if candidate == "kilo" else candidate
                logger.info("AI Brain: Using %s (%s)", self.provider, self.model)
                break
        else:
            self.api_url = ""
            self.auth_key = ""
            self.model = ""
            logger.warning("AI Brain: no configured provider/model pair is available")

    @staticmethod
    def _normalize_model(model: str) -> str:
        if not model:
            return ""
        return str(model).strip()

    def chat(self, user_message: str, current_prefs: str) -> tuple:
        """
        Send a message to the AI and get a response.
        Returns (response_text, action_dict_or_none)
        """
        system_msg = SYSTEM_PROMPT.format(preferences=current_prefs)
        if not self.api_url or not self.auth_key or not self.model:
            return "AI brain is not fully configured. Check ai_provider, ai_api_key, and ai_model.", None

        # Keep conversation manageable (last 10 exchanges)
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        messages = [{"role": "system", "content": system_msg}]
        messages.extend(self.conversation_history)
        messages.append({"role": "user", "content": user_message})

        try:
            headers = {
                "Authorization": f"Bearer {self.auth_key}",
                "Content-Type": "application/json",
            }
            # OpenRouter requires HTTP-Referer header
            if self.provider == "openrouter":
                headers["HTTP-Referer"] = "https://github.com/antigravity-finder"
                headers["X-Title"] = "AntiGravity Finder Bot"

            response = requests.post(
                self.api_url,
                headers=headers,
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.7,
                    "max_tokens": 2048,  # Thinking models need more room for reasoning
                },
                timeout=60
            )

            if response.status_code != 200:
                logger.error("AI API error %d: %s", response.status_code, response.text[:300])
                return f"AI service error ({response.status_code}). I'll try again next time!", None

            data = response.json()
            msg_obj = data.get("choices", [{}])[0].get("message", {})
            ai_message = msg_obj.get("content", "") or ""

            # Thinking models may return content in 'reasoning' field
            if not ai_message and msg_obj.get("reasoning"):
                ai_message = msg_obj.get("reasoning", "")

            if not ai_message:
                return "I couldn't generate a response. Try asking again!", None

            # Save to conversation history
            self.conversation_history.append({"role": "user", "content": user_message})
            self.conversation_history.append({"role": "assistant", "content": ai_message})

            # Extract action if present
            action = self._extract_action(ai_message)

            # Clean the message (remove JSON blocks for display)
            clean_message = self._clean_message(ai_message)

            return clean_message, action

        except requests.exceptions.Timeout:
            return "The AI is taking too long to respond. Please try again!", None
        except requests.exceptions.ConnectionError:
            return "Can't connect to AI service. Check your internet connection!", None
        except Exception as e:
            logger.error("AI brain error: %s", e)
            return f"Something went wrong: {str(e)}", None

    def _extract_action(self, text: str) -> dict:
        """Extract JSON action from the AI response"""
        try:
            # Find JSON block in markdown code fence
            import re
            json_match = re.search(r'```json\s*\n?(.*?)\n?\s*```', text, re.DOTALL)
            if json_match:
                action = json.loads(json_match.group(1))
                if "action" in action:
                    return action

            # Try to find inline JSON with action key
            json_match = re.search(r'\{[^{}]*"action"[^{}]*\}', text)
            if json_match:
                action = json.loads(json_match.group(0))
                if "action" in action:
                    return action
        except (json.JSONDecodeError, IndexError) as e:
            logger.debug("No valid action JSON found: %s", e)

        return None

    def _clean_message(self, text: str) -> str:
        """Remove JSON code blocks and thinking tags from the message for display"""
        import re
        # Remove thinking tags (liquid model outputs <think>...</think>)
        cleaned = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
        # Remove JSON code blocks
        cleaned = re.sub(r'```json\s*\n?.*?\n?\s*```', '', cleaned, flags=re.DOTALL)
        # Remove extra whitespace
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
        return cleaned.strip()

    def reset_conversation(self):
        """Clear conversation history"""
        self.conversation_history = []
