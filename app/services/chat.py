from app.services.llm import ask_llm


def answer_question(question: str, context: str, history: list[dict] | None = None) -> str:
    history = history or []
    convo = ""
    for m in history[-8:]:
        role = "User" if m["role"] == "user" else "Assistant"
        convo += role + ": " + m["content"] + "\n"

    prompt = (
        "You are Gradify AI, the project assistant of a graduation project management platform.\n"
        "You answer questions about ONE project using ONLY the project data and SRS excerpts below.\n\n"
        "PROJECT DATA:\n" + context + "\n\n"
        "CONVERSATION SO FAR:\n" + (convo or "(new conversation)") + "\n\n"
        "RULES:\n"
        "1. Answer in the language of the question. Arabic question, Arabic answer. English question, English answer.\n"
        "2. Use ONLY the project data and the SRS excerpts. If the answer is not there, say clearly that the data does not contain it and say what should be added.\n"
        "3. When an answer comes from an SRS excerpt, cite it at the end of the sentence like (SRS 2).\n"
        "4. Be specific: mention module names, task titles, priorities and numbers when relevant.\n"
        "5. Be concise and structured: short paragraphs or a numbered list. No filler and do not repeat the question.\n"
        "6. Never invent requirements, tasks or dates.\n"
        "7. If the question is unrelated to the project, say politely that you only answer project questions.\n\n"
        "QUESTION: " + question
    )
    return ask_llm(prompt)

