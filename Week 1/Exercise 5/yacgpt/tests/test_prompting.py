import pytest

from app.schemas import ChatMessage
from app.services.agents import AgentSource
from app.services.prompting import PromptError, build_agent_messages, fill_template

TEMPLATE = "Context:\n----\n{context}\n----\nQuestion: {user_input}"


def source(document: str | None = "The robot is called Ada.") -> AgentSource:
    return AgentSource(
        system_prompt="Be concise.",
        prompt_template=TEMPLATE,
        document_text=document,
    )


def user(text: str) -> ChatMessage:
    return ChatMessage(role="user", content=text)


def assistant(text: str) -> ChatMessage:
    return ChatMessage(role="assistant", content=text)


def test_fill_template_inserts_both_values() -> None:
    filled = fill_template(TEMPLATE, "DOC", "What?")

    assert filled.content == "Context:\n----\nDOC\n----\nQuestion: What?"


def test_context_range_slices_the_document() -> None:
    document = "Robots are great."

    filled = fill_template(TEMPLATE, document, "Why?")

    assert filled.context_range is not None
    start, end = filled.context_range
    assert filled.content[start:end] == document


def test_placeholders_may_come_in_any_order() -> None:
    filled = fill_template("Q: {user_input}\nC: {context}", "DOC", "Why?")

    assert filled.content == "Q: Why?\nC: DOC"
    assert filled.context_range is not None
    start, end = filled.context_range
    assert filled.content[start:end] == "DOC"


def test_braces_in_the_document_are_safe() -> None:
    document = '{"key": "value", "set": {1, 2}} {0} {name}'

    filled = fill_template(TEMPLATE, document, "Parse it")

    assert document in filled.content
    assert filled.content.endswith("Question: Parse it")


def test_a_user_input_marker_inside_the_document_is_not_substituted() -> None:
    document = "The marker {user_input} is part of the text."

    filled = fill_template(TEMPLATE, document, "REAL QUESTION")

    assert document in filled.content
    assert filled.content.count("REAL QUESTION") == 1
    assert filled.context_range is not None
    start, end = filled.context_range
    assert filled.content[start:end] == document


def test_a_context_marker_inside_the_question_is_not_substituted() -> None:
    filled = fill_template(TEMPLATE, "DOC", "what is {context}?")

    assert filled.content.endswith("Question: what is {context}?")
    assert filled.content.count("DOC") == 1


def test_context_range_points_to_the_first_occurrence() -> None:
    filled = fill_template("{context} / {context} / {user_input}", "DOC", "Q")

    assert filled.content == "DOC / DOC / Q"
    assert filled.context_range == (0, 3)


def test_template_without_context_has_no_range() -> None:
    filled = fill_template("Only {user_input}", "DOC", "Q")

    assert filled.content == "Only Q"
    assert filled.context_range is None


def test_messages_start_with_the_system_prompt() -> None:
    prompt = build_agent_messages(source(), [user("Who is Ada?")])

    assert prompt.messages[0].role == "system"
    assert prompt.messages[0].content == "Be concise."
    assert [message.role for message in prompt.messages] == ["system", "user"]


def test_only_the_last_user_message_carries_the_document() -> None:
    history = [
        user("First question"),
        assistant("First answer"),
        user("Second question"),
    ]

    prompt = build_agent_messages(source("SECRET DOC"), history)

    assert prompt.messages[1] == history[0]
    assert prompt.messages[2] == history[1]
    assert "SECRET DOC" not in str(prompt.messages[1].content)
    assert "SECRET DOC" not in str(prompt.messages[2].content)
    final = prompt.messages[3].content
    assert isinstance(final, str)
    assert "SECRET DOC" in final
    assert final.endswith("Question: Second question")
    assert sum(str(message.content).count("SECRET DOC") for message in prompt.messages) == 1


def test_context_range_refers_to_the_final_message() -> None:
    prompt = build_agent_messages(source("SECRET DOC"), [user("Hi")])

    final = prompt.messages[-1].content
    assert isinstance(final, str)
    assert prompt.context_range is not None
    start, end = prompt.context_range
    assert final[start:end] == "SECRET DOC"


def test_last_message_must_come_from_the_user() -> None:
    with pytest.raises(PromptError) as error:
        build_agent_messages(source(), [user("Hi"), assistant("Hello")])

    assert error.value.status_code == 422


def test_images_are_rejected() -> None:
    image_message = ChatMessage(
        role="user",
        content=[
            {"type": "text", "text": "What is this?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    )

    with pytest.raises(PromptError) as error:
        build_agent_messages(source(), [image_message])

    assert error.value.status_code == 422
    assert error.value.detail == "Images are not supported with agents yet."


def test_text_only_multimodal_content_is_accepted() -> None:
    message = ChatMessage(
        role="user", content=[{"type": "text", "text": "Plain question"}]
    )

    prompt = build_agent_messages(source(), [message])

    assert str(prompt.messages[-1].content).endswith("Question: Plain question")


def test_agent_without_a_document_is_a_conflict() -> None:
    with pytest.raises(PromptError) as error:
        build_agent_messages(source(None), [user("Hi")])

    assert error.value.status_code == 409
    assert error.value.detail == "This agent has no document yet."
