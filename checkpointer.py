import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from plan_execute import TASK, pe_graph, pe_initial_state
from react_agent import initial_state, logger, react_graph

conn = sqlite3.connect('agent_state.db', check_same_thread=False)
saver = SqliteSaver(conn)

# Компілюємо ReAct-граф із checkpointer
persistent_agent = react_graph.compile(checkpointer=saver)
pe_agent_with_memory = pe_graph.compile(checkpointer=saver, interrupt_after=['executor'])


def demo_between_requests():
    config = {'configurable': {'thread_id': 'chef-chat-001'}}

    # Перший запит - стан зберігається
    result1 = persistent_agent.invoke(
        initial_state('Я вегетаріанець і маю алергію на глютен. Запам\'ятай це.'), config=config
    )
    print(f'Запит 1: {result1["messages"][-1].text}')

    # Другий запит - агент має доступ до попереднього контексту
    result2 = persistent_agent.invoke(
        initial_state('Що мені приготувати до 20 хвилин?'), config=config
    )
    print(f'Запит 2: {result2["messages"][-1].text}')

    # Отримуємо знімок стану
    snapshot = persistent_agent.get_state(config)
    print(f'Thread: chef-chat-001')
    print(f'Кількість повідомлень: {len(snapshot.values.get("messages", []))}')
    print(f'Наступний вузол: {snapshot.next}')
    print(f'Конфігурація: {snapshot.config}')


if __name__ == '__main__':
    config = {'configurable': {'thread_id': 'dinner-001'}}
    state = pe_agent_with_memory.get_state(config)

    if state.next:
        print(f'Restored state: step={state.values.get("current_step_idx")}')
        print(f'Plan: {state.values.get("plan")}')
        print(f'Results so far: {state.values.get("completed_steps")}')

        while state.next:
            result = pe_agent_with_memory.invoke(None, config)
            state = pe_agent_with_memory.get_state(config)
            print(f'Steps completed: {result["current_step_idx"]}')
        print(f'Фінальна відповідь: {result["response"]}')
        logger.save('trajectory_checkpointer.json')
    else:
        demo_between_requests()

        result = pe_agent_with_memory.invoke(pe_initial_state(TASK), config=config)
        print(f'Plan: {result["plan"]}')
        print(f'Steps completed: {result["current_step_idx"]}')
        print(f'Наступний вузол: {pe_agent_with_memory.get_state(config).next}')
