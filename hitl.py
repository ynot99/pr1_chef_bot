import json

from checkpointer import saver
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from react_agent import SYSTEM_PROMPT, llm
from tools import order_delivery, safe_tools

hitl_tools = safe_tools + [order_delivery]
llm_with_hitl_tools = llm.bind_tools(hitl_tools)


def hitl_agent_node(state: MessagesState) -> dict:
    """Вузол агента з HITL-інструментами."""
    messages = state['messages']
    system = SystemMessage(
        content=(
            SYSTEM_PROMPT + '\nТакож ти маєш інструмент order_delivery для замовлення продуктів. '
            'Це ризикова операція - система запитає підтвердження оператора.'
        )
    )
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [system] + messages
    response = llm_with_hitl_tools.invoke(messages)
    return {'messages': [response]}


def is_risky_tool(state: MessagesState) -> str:
    """Перевіряє, чи останній tool_call є ризиковим."""
    last = state['messages'][-1]
    if hasattr(last, 'tool_calls') and last.tool_calls:
        for tc in last.tool_calls:
            if tc['name'] == 'order_delivery':
                return 'risky'
        return 'safe_tools'
    return END


hitl_graph = StateGraph(MessagesState)
hitl_graph.add_node('agent', hitl_agent_node)
hitl_graph.add_node('safe_tools', ToolNode(safe_tools))
hitl_graph.add_node('risky_tools', ToolNode([order_delivery]))

hitl_graph.add_edge(START, 'agent')
hitl_graph.add_conditional_edges(
    'agent', is_risky_tool, {'safe_tools': 'safe_tools', 'risky': 'risky_tools', END: END}
)
hitl_graph.add_edge('safe_tools', 'agent')
hitl_graph.add_edge('risky_tools', 'agent')

# Компілюємо з interrupt_before на ризиковому вузлі
hitl_agent = hitl_graph.compile(checkpointer=saver, interrupt_before=['risky_tools'])

QUERY = (
    'Замов доставку продуктів для гречки з грибами: гречка 150 г, печериці 250 г, '
    'цибуля 100 г, олія 20 г. Адреса: вул. Хрещатик, 1, Київ. Час доставки 18:00-19:00.'
)


def demo_hitl(thread_id: str, approval: bool):
    """Демонстрація Human-in-the-Loop."""
    config = {'configurable': {'thread_id': thread_id}}
    print(f'Сценарій: {thread_id}')

    hitl_agent.invoke({'messages': [HumanMessage(content=QUERY)]}, config=config)

    snapshot = hitl_agent.get_state(config)
    print(f'Наступний вузол: {snapshot.next}')
    if not snapshot.next:
        print(f'Агент не викликав order_delivery: {snapshot.values["messages"][-1].text}')
        return

    # Показуємо, що саме агент хоче зробити
    pending = snapshot.values['messages'][-1]
    for tc in pending.tool_calls:
        print(f'Інструмент: {tc["name"]}')
        print(f'Аргументи: {json.dumps(tc["args"], ensure_ascii=False)}')

    print('Оператор затвердив операцію.' if approval else 'Оператор відхилив операцію.')

    if approval:
        # Продовжуємо виконання (None = без нових повідомлень)
        result = hitl_agent.invoke(None, config=config)
    else:
        # Відхилення: додаємо повідомлення про відмову
        result = hitl_agent.invoke(
            {
                'messages': [
                    ToolMessage(
                        content='Операцію відхилено оператором.',
                        tool_call_id=pending.tool_calls[0]['id'],
                    )
                ]
            },
            config=config,
        )

    tool_results = [m.text for m in result['messages'] if isinstance(m, ToolMessage)]
    print(f'Результат інструмента: {tool_results[-1] if tool_results else None}')
    print(f'Відповідь агента: {result["messages"][-1].text}')


if __name__ == '__main__':
    demo_hitl('hitl-approve', approval=True)
    demo_hitl('hitl-reject', approval=False)
