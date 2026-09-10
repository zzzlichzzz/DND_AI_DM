"""Прикладные контроллеры сетевой игры.

Модули этого пакета работают с единым экземпляром GameServer, но не импортируют
server.py обратно. Сам server.py остаётся точкой сборки, транспортом и оркестратором.

Пакет разделён по обязанностям, а не по порядку вызовов:
- contract и names — публичный протокол и сопоставление имён;
- views, health, character, items и gear — карточка и её представления;
- action_economy, class_features, item_actions, direct_attacks и spells — действия игрока;
- battlefield и battle_completion — ход боя и его завершение;
- trade, journal, effects и debug — остальные прикладные команды.

Контроллеры вызывают соседние обязанности только через self.method(...). Это сохраняет
единые state, подключения и память раунда без обратного импорта composition root.
"""
