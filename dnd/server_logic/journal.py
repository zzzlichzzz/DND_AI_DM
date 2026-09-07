try:
    from ..state import knowledge_for, merge_knowledge, save_state
except ImportError:
    from state import knowledge_for, merge_knowledge, save_state


class JournalMixin:
    async def add_fact(self, writer, name, text):
        """Пишет запись в журнал, известную всем. Личные записи приходят из личных блоков сцены."""
        text = " ".join(text.split())
        if not text:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /know ТЕКСТ. Запись остаётся "
                                                "в журнале и не попадает под сжатие."})
            return
        knowledge, dropped = merge_knowledge(self.state["knowledge"],
                                             [{"text": text, "knows": [],
                                               "round": self.state.get("round") or 0}])
        self.state["knowledge"] = knowledge
        save_state(self.state)
        # Запись объявляем всем: так тихо подложить себе «я нашёл легендарный меч»
        # не получится, а хост всегда может убрать её через /forget.
        await self.system(f"{name} записал в журнал: {text}")
        if dropped:
            print(f"вытеснено записей журнала по лимиту: {dropped}")
        await self.send_state()

    def knowledge_report(self, name):
        facts = knowledge_for(self.state["knowledge"], name)
        if not facts:
            return "В журнале пока ничего нет."
        numbered = "\n".join(
            f"{number}. " + (f"[раунд {entry['round']}] " if entry["round"] else "")
            + entry["text"] + (" — знаешь только ты" if entry["secret"] else "")
            for number, entry in enumerate(facts, 1))
        return f"Твой журнал ({len(facts)}):\n{numbered}"

    async def forget_fact(self, writer, name, argument):
        """Номер берётся из СВОЕГО списка /knowledge: чужие тайны нумеровать нечем."""
        facts = knowledge_for(self.state["knowledge"], name)
        argument = argument.strip()
        if not argument.isdigit() or not 1 <= int(argument) <= len(facts):
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /forget НОМЕР из /knowledge "
                                                f"(доступно 1..{len(facts)})."})
            return
        target = facts[int(argument) - 1]["text"]
        self.state["knowledge"] = [entry for entry in self.state["knowledge"]
                                   if entry["text"] != target]
        save_state(self.state)
        await self.system(f"{name} убрал из журнала запись: {target}")
        await self.send_state()
