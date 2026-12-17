# Chef Bot: асистент рецептів та харчування (Варіант 13)

## 1. Опис проєкту
Агентна система на LangGraph, яка шукає рецепти, рахує КБЖВ, масштабує рецепти на іншу кількість порцій, пропонує заміни інгредієнтів, оцінює вартість та замовляє доставку продуктів.

LLM провайдер: Google Gemini, модель `gemini-3.5-flash-lite`.

Дані (рецепти, інгредієнти, ціни) вигадані (mock) і лежать у `data.py`: 8 рецептів, 17 інгредієнтів з КБЖВ та ціною за кг.

## 2. Архітектура
**Tools** (`tools.py`), кожен з Pydantic-схемою (`BaseModel`, `Field`, `field_validator`) і JSON-виходом `{status, data/error}`:
- `recipe_search(ingredients, diet_type, max_time_min)` - пошук рецептів;
- `nutrition_calc(ingredients_with_grams)` - КБЖВ;
- `scale_recipe(recipe_id, target_servings)` - масштабування на N порцій;
- `ingredient_substitute(ingredient, reason)` - заміна інгредієнта;
- `cost_estimate(ingredients_list)` - вартість у гривнях;
- `order_delivery(items, address, time_slot)` - замовлення доставки, ризиковий tool (HITL).

**ReAct-агент** (`react_agent.py`): вузли `agent` та `tools`, `tools_condition` між ними.
Захисні механізми: `MAX_STEPS = 10`, `TIMEOUT_SEC = 120`, детекція повторного виклику того самого tool з тими самими аргументами. Кожен крок записується у JSON-лог (`trajectory.json`).

**Plan-and-Execute** (`plan_execute.py`):
- `planner` - structured output `Plan {goal, steps, reasoning}`;
- `executor` - виконує поточний крок ReAct-агентом;
- `replanner` - structured output `ReplanDecision {action, updated_plan, final_answer, reasoning}`;
- `should_continue` - завершує, якщо є відповідь, кроки закінчились або було більше 3 переплановувань.

**Checkpointer** (`checkpointer.py`): `SqliteSaver` з файлом `agent_state.db`.

**Agentic RAG** (`knowledge.py`): ChromaDB, 10 документів, tool `knowledge_search` (топ-3).

**HITL** (`hitl.py`): граф `agent`, `safe_tools`, `risky_tools`; `interrupt_before=['risky_tools']`.

## 3. Інструкція запуску
1. Перейти в директорію: `cd pr1_chef_bot`.
2. Встановити залежності: `pip install -r requirements.txt`.
3. Налаштувати API-ключ: `export GOOGLE_API_KEY="..."` або файл `.env`.
4. Запустити:
    - `python react_agent.py` - ReAct-агент на 3 запитах, зберігає `trajectory.json`;
    - `python plan_execute.py` - Plan-and-Execute на завданні варіанта;
    - `python checkpointer.py` двічі - перший запуск зупиняється після кроку 1, другий відновлює стан і продовжує;
    - `python hitl.py` - сценарії approve та reject;
    - `pytest test_tools.py -v` - тести (без API).

Між викликами LLM стоїть `InMemoryRateLimiter` (0.2 запиту на секунду) через ліміт безкоштовного Gemini API.

## 4. Приклади використання
Повні виводи - у `demo_outputs/`.

**ReAct: агент сам обирає tool або RAG**

| Запит | Інструменти | Кроків |
|---|---|---|
| Що можна приготувати з помідорів до 20 хвилин? | `recipe_search` | 2 |
| Скільки калорій у 200 г гречки і 100 г печериць? | `nutrition_calc` (653 ккал) | 2 |
| Чи можна гречку людям з алергією на глютен? | `knowledge_search` × 2 | 3 |

**Plan-and-Execute** (завдання варіанта, вечеря для 6 осіб):
- план з 4 кроків: пошук страв, КБЖВ, масштабування, вартість;
- обрано r2 (овочеве рагу), r5 (гречка з грибами), r6 (суп із сочевиці): всі вегетаріанські та без глютену;
- масштабування x3, вартість 314.55 грн;
- replanner: 3 рази `continue`, потім `finish`.

**Checkpointer**
- між запитами (`thread_id = chef-chat-001`): після "Я вегетаріанець і маю алергію на глютен" агент на запит "Що мені приготувати до 20 хвилин?" запропонував лише r4 та r7; `get_state()` показав 6 повідомлень;
- відновлення після переривання (`thread_id = dinner-001`):

Перший запуск:
```
Steps completed: 1
Наступний вузол: ('replanner',)
```

Другий запуск:
```
Restored state: step=1
Steps completed: 2
Steps completed: 3
Steps completed: 1
Steps completed: 2
Steps completed: 2
```
Після кроку 3 replanner обрав `replan`, тому лічильник почався знову з 1. Вартість меню: 461.10 грн.

**HITL**
```
Наступний вузол: ('risky_tools',)
Інструмент: order_delivery
Аргументи: {"items": [гречка 150, печериці 250, цибуля 100, олія 20], "address": "вул. Хрещатик, 1, Київ", "time_slot": "18:00-19:00"}
```
- approve: `{"status": "ok", "data": {"order_id": "ORD-7d11f195", ..., "total_uah": 39.9}}`;
- reject: tool не виконався, агент отримав "Операцію відхилено оператором." і повідомив користувача.

## 5. Результати тестів
`pytest test_tools.py -v`: **25 passed** (повний вивід у `pytest_output.txt`).
- 12 тестів Pydantic-схем: невідомий інгредієнт, невідома дієта, від'ємний час, вага 0, порожній список, від'ємна кількість порцій, невідомий рецепт, неправильний `time_slot` та інші;
- 9 тестів tools: результати та помилки (`status: error`);
- 4 тести ReAct-циклу без API (LLM замінено на заглушку): повний цикл agent, tools, agent; max_steps; timeout; детекція повторів.

## 6. Аналітичні питання
**1. Як Plan-and-Execute декомпозує планування вечері з обмеженнями?**
Planner розбив задачу на кроки під конкретні tools: знайти страви для обох обмежень (`recipe_search`), порахувати КБЖВ (`nutrition_calc`), масштабувати на 6 осіб (`scale_recipe`), оцінити вартість (`cost_estimate`). Обмеження (вегетаріанець, без глютену) враховані вже на першому кроці: обрано страви, що підходять усім.

**2. Як field_validator захищає від некоректних параметрів?**
`grams` має `gt=0`, тому вага 0 не проходить. `target_servings` має `ge=1, le=50`, тому від'ємна кількість порцій не проходить. `field_validator` перевіряє, що інгредієнт і рецепт є в базі, а `time_slot` має формат HH:MM-HH:MM і початок раніше кінця. Помилка повертається LLM з підказкою, і вона може виправити параметри.

**3. Навіщо RAG із таблицями калорійності, якщо є tool nutrition_calc?**
`nutrition_calc` рахує точні числа лише для інгредієнтів з нашої бази. RAG дає пояснення та правила: скільки калорій потрібно на день, чому олія така калорійна, які продукти без глютену. Tool відповідає "скільки", а база знань "чому" та "що можна".

**4. Сценарій, де replanner змінює план (інгредієнт недоступний).**
У `data.py` риби немає в наявності (`OUT_OF_STOCK`), тому `cost_estimate` для рецепта r8 повертає `status: error`. Replanner бачить помилку в результатах і може обрати `replan`: замінити рибу через `ingredient_substitute(reason='unavailable')` на курку або взяти іншу страву. У нашому прогоні replan трапився з іншої причини: у другому запуску `checkpointer.py` replanner переставив незавершені кроки.

**5. Чому замовлення доставки потребує HITL?**
Це незворотна дія з оплатою: LLM може помилитися з адресою, часом або кількістю продуктів. `interrupt_before` зупиняє граф до виконання tool, людина бачить усі аргументи і вирішує. У демо після reject tool не виконався.

## 7. Обмеження
- дані вигадані (8 рецептів, 17 інгредієнтів);
- embedding model ChromaDB (`all-MiniLM-L6-v2`) навчена на англійській, для української пошук менш точний;
- база знань in-memory, створюється при кожному запуску;
- у демо HITL рішення оператора задане в коді, без `input()`;
- replanner не завжди потрібен: у демо Plan-and-Execute він лише 3 рази сказав `continue`.

## 8. Структура файлів
- `data.py` - mock-дані: рецепти, інгредієнти, заміни;
- `tools.py` - Pydantic-схеми та tools;
- `knowledge.py` - ChromaDB + `knowledge_search`;
- `logger.py` - TrajectoryLogger;
- `react_agent.py` - ReAct-агент із захисними механізмами;
- `plan_execute.py` - planner, executor, replanner;
- `checkpointer.py` - SqliteSaver, відновлення стану;
- `hitl.py` - `interrupt_before` для `order_delivery`;
- `test_tools.py` - тести pytest;
- `requirements.txt` - залежності;
- `trajectory.json` - JSON-лог траєкторії ReAct-агента (генерується);
- `trajectory_plan_execute.json`, `trajectory_checkpointer.json` - логи Plan-and-Execute (генеруються);
- `agent_state.db` - SQLite зі збереженим станом (генерується);
- `pytest_output.txt`, `demo_outputs/` - результати запусків.
