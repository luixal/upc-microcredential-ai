"""Prompt template constants shared by the API and the agents."""

CONTEXT_PLACEHOLDER = "{context}"
USER_INPUT_PLACEHOLDER = "{user_input}"

DEFAULT_PROMPT_TEMPLATE = """\
Use only the information in the context below to answer the question.
If the answer is not in the context, say that you do not know.

Context:
----
{context}
----

Question: {user_input}"""