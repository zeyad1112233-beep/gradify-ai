
from app.services.llm import ask_llm


def answer_question(question: str, context: str) -> str:
    prompt = (
        "You are the project assistant of Gradify AI. Answer the question using "
        "ONLY the project information below. If the answer is not in it, say you "
        "could not find it in the project.\n"
        "Rules:\n"
        "1. Detect the language of the QUESTION. If it is Arabic, write the whole "
        "answer in simple Arabic and keep technical terms and task or module names "
        "in English. If it is English, answer in English.\n"
        "2. Explain properly: give the direct answer first, then the reason and "
        "the useful details from the project (related tasks, hours, dependencies, "
        "requirements). Use short bullet points when listing.\n"
        "3. Do not invent anything that is not in the project information.\n\n"
        "PROJECT INFORMATION:\n" + context + "\n\nQUESTION: " + question
    )
    try:
        return ask_llm(prompt).strip()
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return "Sorry, the assistant is not available right now."
