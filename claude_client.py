#!/usr/bin/env python3
"""Anthropic Claude API client for chatbot."""

import anthropic
from typing import List, Dict, Any
from config import Config


class ClaudeClient:
    """Client for interacting with Anthropic's Claude API."""

    def __init__(self):
        Config.validate()
        self.client = anthropic.Anthropic(api_key=Config.ANTHROPIC_API_KEY)
        self.model = Config.ANTHROPIC_MODEL
        self.conversation_history: List[Dict[str, str]] = []

    def start_chat(self, tools: List[Dict[str, Any]] = None):
        """Start a new chat session (resets history)."""
        self.conversation_history = []
        return self

    def send_message(self, message: str, tools: List[Dict[str, Any]] = None) -> str:
        """Send a message and get a response from Claude."""
        # Build system prompt with available tools
        if tools:
            tool_descriptions = "\n".join(
                [f"- {tool['name']}: {tool['description']}" for tool in tools]
            )
            system_prompt = f"""You are a helpful assistant with access to tools.
Available tools:
{tool_descriptions}

When you need to use a tool, indicate it clearly by saying "I'll use the [tool_name] tool"
followed by the parameters. The system will execute the tool and provide results."""
        else:
            system_prompt = "You are a helpful assistant."

        # Append user message to history
        self.conversation_history.append({"role": "user", "content": message})

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=system_prompt,
                messages=self.conversation_history,
            )
            reply = response.content[0].text

            # Append assistant reply to history
            self.conversation_history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            return f"Error: {str(e)}"


if __name__ == "__main__":
    # Test the client
    client = ClaudeClient()
    response = client.send_message("Hello, how are you?")
    print(response)
