"""Owner-requested public questions. Only the typed question goes to Gemini."""
from server import gemini_chat, playbooks
from server.skills import register
from server.skills.base import Skill, SkillResult


class QuickSkill(Skill):
    name = "quick"
    description = "Ask Gemini a standalone public question. No history, files or actions."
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
        return SkillResult("failed", f"Gemini couldn't answer ({reason}). Ordinary chat is still available.")


register(QuickSkill())
