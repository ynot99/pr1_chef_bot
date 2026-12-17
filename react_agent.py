import json
import time
from typing import Annotated, TypedDict

from dotenv import load_dotenv
from knowledge import knowledge_search
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from logger import TrajectoryLogger
from tools import safe_tools

load_dotenv()

llm = ChatGoogleGenerativeAI(
    model='gemini-3.5-flash-lite',
    # Не частіше 1 запиту на 5 секунд через ліміт безкоштовного Gemini API
    rate_limiter=InMemoryRateLimiter(requests_per_second=0.2),
)

react_tools = safe_tools + [knowledge_search]
llm_with_tools = llm.bind_tools(react_tools)

SYSTEM_PROMPT = """Ти - кулінарний асистент Chef Bot. Відповідай українською мовою.
Ти маєш доступ до інструментів: recipe_search, nutrition_calc, scale_recipe,
ingredient_substitute, cost_estimate, knowledge_search.
Рецепти, КБЖВ, вагу та вартість бери з інструментів, не рахуй самостійно.
Для довідкових питань про харчування, дієти, алергії та техніки використовуй knowledge_search.
Якщо інструмент повернув status error, виправ параметри або повідом користувача.
Відповідай стисло та по суті."""

# Захист від зациклення: максимум кроків і секунд на один запит
MAX_STEPS = 10
TIMEOUT_SEC = 120

logger = TrajectoryLogger()


class GuardedState(TypedDict):
    # step_count, start_time і last_tool_calls потрібні лише для захисту
    messages: Annotated[list, add_messages]
    step_count: int
    start_time: float
    last_tool_calls: list


def guarded_agent_node(state: GuardedState) -> dict:
    """Агент із захистом від зациклення та перевищення часу."""
    step = state.get('step_count', 0) + 1
    start = state.get('start_time') or time.time()
    elapsed = time.time() - start

    if step > MAX_STEPS:
        return {
            'messages': [AIMessage(content=f'Досягнуто ліміт у {MAX_STEPS} кроків.')],
            'step_count': step,
        }

    if elapsed > TIMEOUT_SEC:
        return {
            'messages': [AIMessage(content=f'Перевищено таймаут ({TIMEOUT_SEC} с).')],
            'step_count': step,
        }

    messages = state['messages']
    # Додаємо системний промпт, якщо його ще немає
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + messages
    response = llm_with_tools.invoke(messages)

    current_calls = [
        [tc['name'], json.dumps(tc['args'], sort_keys=True, ensure_ascii=False)]
        for tc in response.tool_calls
    ]
    # Той самий tool з тими самими аргументами двічі поспіль - зупиняємо агента
    if current_calls and current_calls == state.get('last_tool_calls', []):
        return {
            'messages': [AIMessage(content='Виявлено повторення дій. Завершую цикл.')],
            'step_count': step,
        }

    return {
        'messages': [response],
        'step_count': step,
        'start_time': start,
        'last_tool_calls': current_calls,
    }


def agent_node_logged(state: GuardedState) -> dict:
    """Виконує guarded_agent_node і записує крок у logger."""
    result = guarded_agent_node(state)
    response = result['messages'][0]
    logger.log_step(
        len(logger.steps) + 1,
        'agent',
        state['messages'][-1].text,
        response.text,
        [tc['name'] for tc in getattr(response, 'tool_calls', [])],
    )
    return result


tool_node = ToolNode(react_tools)


def tools_node_logged(state: GuardedState) -> dict:
    """Виконує tool_node і записує крок у logger."""
    result = tool_node.invoke(state)
    tool_calls = state['messages'][-1].tool_calls
    logger.log_step(
        len(logger.steps) + 1,
        'tools',
        ', '.join(f'{tc["name"]}({tc["args"]})' for tc in tool_calls),
        '\n'.join(msg.text for msg in result['messages']),
        [tc['name'] for tc in tool_calls],
    )
    return result


# Цикл: agent -> tools -> agent, поки LLM викликає tools
react_graph = StateGraph(GuardedState)
react_graph.add_node('agent', agent_node_logged)
react_graph.add_node('tools', tools_node_logged)
react_graph.add_edge(START, 'agent')
react_graph.add_conditional_edges(
    'agent', tools_condition, {'tools': 'tools', END: END}
)
react_graph.add_edge('tools', 'agent')

react_agent = react_graph.compile()


def initial_state(query: str) -> dict:
    return {
        'messages': [HumanMessage(content=query)],
        'step_count': 0,
        'start_time': time.time(),
        'last_tool_calls': [],
    }


if __name__ == '__main__':
    test_queries = [
        'Що можна приготувати з помідорів до 20 хвилин?',
        'Скільки калорій у 200 г гречки і 100 г печериць?',
        'Чи можна гречку людям з алергією на глютен?',
    ]

    for query in test_queries:
        result = react_agent.invoke(initial_state(query))
        tools_used = [
            tc['name']
            for msg in result['messages']
            for tc in getattr(msg, 'tool_calls', [])
        ]
        print(f'Запит: {query}')
        print(f'Відповідь: {result["messages"][-1].text}')
        print(f'Інструменти: {tools_used}')
        print(f'Кроків: {result["step_count"]}')

    logger.save('trajectory.json')
