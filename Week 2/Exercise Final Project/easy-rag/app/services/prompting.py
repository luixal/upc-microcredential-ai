"""Build the prompt sent to the model for a chat with an agent."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.prompts import CONTEXT_PLACEHOLDER, USER_INPUT_PLACEHOLDER
from app.schemas import ChatMessage, ImagePart

_PLACEHOLDER = re.compile(
    re.escape(CONTEXT_PLACEHOLDER) + "|" + re.escape(USER_INPUT_PLACEHOLDER)
)


class PromptError(Exception):
    """The chat request cannot be turned into an agent prompt."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class FilledTemplate:
    """A filled template and where the context sits inside it."""

    content: str
    context_range: tuple[int, int] | None


@dataclass(frozen=True)
class AgentPrompt:
    """The messages sent upstream for an agent chat."""

    messages: list[ChatMessage]
    context_range: tuple[int, int] | None


def fill_template(template: str, context: str, user_input: str) -> FilledTemplate:
    """Fill ``{context}`` and ``{user_input}`` in a single pass.

    Values are inserted verbatim and never re-scanned, so braces (or a literal
    ``{user_input}``) inside the context cannot break or alter the prompt.
    ``context_range`` gives the character offsets of the first inserted
    context, or None when the template has no ``{context}``.
    """
    parts: list[str] = []
    length = 0
    position = 0
    context_range: tuple[int, int] | None = None

    for match in _PLACEHOLDER.finditer(template):
        literal = template[position : match.start()]
        parts.append(literal)
        length += len(literal)

        if match.group() == CONTEXT_PLACEHOLDER:
            value = context
            if context_range is None:
                context_range = (length, length + len(value))
        else:
            value = user_input
        parts.append(value)
        length += len(value)
        position = match.end()

    parts.append(template[position:])
    return FilledTemplate(content="".join(parts), context_range=context_range)


def validate_agent_messages(messages: Sequence[ChatMessage]) -> None:
    """Reject requests an agent cannot answer.

    Raises:
        PromptError: 422 when the last message is not from the user or when any
            message carries an image.
    """
    last = messages[-1]
    if last.role != "user":
        raise PromptError(422, "The last message must be from the user.")
    if any(
        isinstance(part, ImagePart)
        for message in messages
        if not isinstance(message.content, str)
        for part in message.content
    ):
        raise PromptError(422, "Images are not supported with agents yet.")


def build_agent_messages(
    system_prompt: str,
    prompt_template: str,
    context: str,
    messages: Sequence[ChatMessage],
) -> AgentPrompt:
    """Return the messages to send upstream when chatting with an agent.

    The system prompt comes first, earlier turns are kept as the client sent
    them, and only the last user message is replaced by the template filled with
    the retrieved context and the question.

    Raises:
        PromptError: 422 for unsupported messages.
    """
    validate_agent_messages(messages)
    filled = fill_template(prompt_template, context, messages[-1].text)
    upstream = [
        ChatMessage(role="system", content=system_prompt),
        *messages[:-1],
        ChatMessage(role="user", content=filled.content),
    ]
    return AgentPrompt(messages=upstream, context_range=filled.context_range)