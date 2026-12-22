"""Explicit public questions stay isolated even on a provider fallback."""
import json

from server import codex_router, config, gemini_chat, general_chat, playbooks
from server.skills import register
from server.skills.base import Skill, SkillResult


class QuickSkill(Skill):
    name = "quick"
    description = "Gemini for standalone General questions and /quick. No history, files or actions."
    help_line = "/quick <public question> — free Gemini API. Keep personal information out."
    expose_to_agent = False
    final_output = True

    async def run(self, prompt="", **kwargs):
        question = prompt.strip()
        if not question:
            return SkillResult("blocked", self.help_line)
        if (kwargs.get("reply_context") or not playbooks.allows_selection(question)
                or len(question) > 500 or not gemini_chat.public_text(question)):
            return SkillResult("blocked", "Use ordinary chat for private information, files and follow-ups. Nothing was sent to Gemini.")
        answer, reason = await gemini_chat.ask(question)
        if answer:
            return SkillResult("succeeded", answer, data={"model": gemini_chat.MODEL})
        if reason == "handoff":
            return SkillResult("blocked", "That needs live information or tools. Ask in ordinary chat. No action was taken.")
        # Never turn an explicit answer-only request into a tool-enabled turn.
        try:
            raw = await codex_router.decide(general_chat.INSTRUCTIONS,
                "NEW USER MESSAGE:\n" + question, timeout=30, routing_decision=True)
            decision = json.loads(raw)
            if general_chat.answer_only(decision):
                return SkillResult("succeeded", decision["reply"].strip(),
                    data={"model": config.CODEX_SHELL_MODEL, "fallback": reason})
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            pass
        return SkillResult("failed", "Gemini and Codex couldn't answer this quick question. No action was taken.")


register(QuickSkill())
