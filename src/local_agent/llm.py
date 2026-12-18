"""The only module that knows which model backend is in use."""

import openai
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from local_agent import config

# What a frontend should catch when the model server fails or isn't running.
ModelError = openai.APIError


def get_model() -> BaseChatModel:
    """Chat model served by llama-server's OpenAI-compatible API."""
    return ChatOpenAI(
        base_url=config.LLM_BASE_URL,
        # llama-server serves whatever it was started with and checks no key,
        # but the client requires both values.
        model="local",
        api_key="not-needed",
        max_retries=0,
    )
