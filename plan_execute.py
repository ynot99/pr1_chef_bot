from typing import Annotated, Literal, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
from react_agent import initial_state, llm, logger, react_agent


class PlanStep(BaseModel):
    """Один крок плану."""

    step_id: int = Field(..., description='Номер кроку (починаючи з 1)')
    description: str = Field(..., description='Опис дії', max_length=500)
    tool_name: Optional[str] = Field(
        None, description='Назва інструмента, якщо потрібен'
    )


class Plan(BaseModel):
    """Структурований план виконання задачі."""

    goal: str = Field(..., description='Мета задачі')
    steps: list[PlanStep] = Field(
        ..., description='Список кроків', min_length=1, max_length=15
    )
    reasoning: str = Field(..., description='Обґрунтування плану')


class ReplanDecision(BaseModel):
    """Рішення replanner-а."""

    action: Literal['continue', 'replan', 'finish'] = Field(
        ...,
        description='continue=виконувати наступний крок, replan=переплановувати, finish=завершити',
    )
    updated_plan: Optional[list[str]] = Field(
        None, description="Новий план (якщо action='replan')"
    )
    final_answer: Optional[str] = Field(
        None, description="Фінальна відповідь (якщо action='finish')"
    )
    reasoning: str = Field(..., description='Обґрунтування рішення')


class PlanExecuteState(TypedDict):
    messages: Annotated[list, add_messages]
    task: str
    plan: list[str]
    completed_steps: list[str]
    current_step_idx: int
    response: str
    replan_count: int


def planner_node(state: PlanExecuteState) -> dict:
    """Генерує план для задачі."""
    task = state['task']
    structured_planner = llm.with_structured_output(Plan, method='function_calling')

    # Retry-логіка: Gemini іноді повертає None
    plan_obj = None
    for attempt in range(3):
        plan_obj = structured_planner.invoke(
            f'Склади покроковий план для виконання задачі: {task}. '
            f'Кожен крок має бути конкретною дією, яку можна виконати за допомогою '
            f'інструментів: recipe_search, nutrition_calc, scale_recipe, '
            f'ingredient_substitute, cost_estimate, knowledge_search.'
        )
        if plan_obj is not None and plan_obj.steps:
            break

    # Fallback: план не отримали, тому вся задача стає одним кроком
    if plan_obj is None or not plan_obj.steps:
        return {
            'plan': [task],
            'current_step_idx': 0,
            'completed_steps': [],
            'replan_count': 0,
        }

    steps = [s.description for s in plan_obj.steps]
    logger.log_step(len(logger.steps) + 1, 'planner', task, '\n'.join(steps))
    return {
        'plan': steps,
        'current_step_idx': 0,
        'completed_steps': [],
        'replan_count': 0,
    }


def executor_node(state: PlanExecuteState) -> dict:
    """Виконує поточний крок плану за допомогою ReAct-агента."""
    idx = state['current_step_idx']
    plan = state['plan']

    if idx >= len(plan):
        return {'response': 'Усі кроки плану виконано.'}

    step_desc = plan[idx]
    context = ''
    if state['completed_steps']:
        context = '\nПопередні результати:\n' + '\n'.join(
            f'- Крок {i+1}: {r}' for i, r in enumerate(state['completed_steps'])
        )

    prompt = (
        f'Виконай наступний крок: {step_desc}\n'
        f'Це крок {idx+1} з {len(plan)} загального плану.{context}\n'
        f'Використовуй інструменти за потребою. Поверни стислий результат.'
    )

    # Кожен крок виконує окремий запуск ReAct-агента
    result = react_agent.invoke(initial_state(prompt))
    step_result = result['messages'][-1].text

    completed = state['completed_steps'] + [step_result]
    return {'completed_steps': completed, 'current_step_idx': idx + 1}


def replanner_node(state: PlanExecuteState) -> dict:
    """Оцінює прогрес і вирішує: продовжити, переплановувати чи завершити."""
    structured_replanner = llm.with_structured_output(
        ReplanDecision, method='function_calling'
    )

    completed_summary = '\n'.join(
        f'Крок {i+1}: {r}' for i, r in enumerate(state['completed_steps'])
    )
    remaining = state['plan'][state['current_step_idx'] :]
    remaining_summary = '\n'.join(
        f'Крок {i+1}: {s}'
        for i, s in enumerate(remaining, state['current_step_idx'] + 1)
    )

    decision = None
    for attempt in range(3):
        decision = structured_replanner.invoke(
            f'Завдання: {state["task"]}\n\n'
            f'Виконані кроки:\n{completed_summary}\n\n'
            f'Залишились кроки:\n{remaining_summary or "(немає)"}\n\n'
            f"Вирішуй: якщо завдання виконано - 'finish' (обов'язково вкажи final_answer); "
            f"якщо план треба змінити - 'replan'; якщо все ок - 'continue'."
        )
        if decision is not None:
            break

    # Fallback: є ще кроки - продовжуємо, немає - завершуємо
    if decision is None:
        if remaining:
            return {}
        return {'response': 'Завдання виконано (replanner не відповів).'}

    logger.log_step(
        len(logger.steps) + 1,
        'replanner',
        completed_summary[-500:],
        f'{decision.action}: {decision.reasoning}',
    )

    if decision.action == 'finish':
        return {'response': decision.final_answer or 'Завдання виконано.'}
    elif decision.action == 'replan' and decision.updated_plan:
        return {
            'plan': decision.updated_plan,
            'current_step_idx': 0,
            'completed_steps': state['completed_steps'],
            'replan_count': state.get('replan_count', 0) + 1,
        }
    else:
        return {}


def should_continue(state: PlanExecuteState) -> str:
    """Визначає наступний вузол після replanner."""
    if state.get('response'):
        return 'finish'
    # Не більше 3 переплановувань, щоб не зациклитися
    if state.get('replan_count', 0) > 3:
        return 'finish'
    if state['current_step_idx'] >= len(state['plan']):
        return 'finish'
    return 'execute'


# planner -> executor -> replanner, далі знову executor або кінець
pe_graph = StateGraph(PlanExecuteState)
pe_graph.add_node('planner', planner_node)
pe_graph.add_node('executor', executor_node)
pe_graph.add_node('replanner', replanner_node)

pe_graph.add_edge(START, 'planner')
pe_graph.add_edge('planner', 'executor')
pe_graph.add_edge('executor', 'replanner')
pe_graph.add_conditional_edges(
    'replanner', should_continue, {'execute': 'executor', 'finish': END}
)

pe_agent = pe_graph.compile()

TASK = (
    'Склади план вечері для 6 осіб (один вегетаріанець, один з алергією на глютен). '
    'Знайди 3 страви, порахуй КБЖВ, масштабуй рецепти, оціни загальну вартість.'
)


def pe_initial_state(task: str) -> dict:
    return {
        'task': task,
        'messages': [],
        'plan': [],
        'completed_steps': [],
        'current_step_idx': 0,
        'response': '',
        'replan_count': 0,
    }


if __name__ == '__main__':
    result = pe_agent.invoke(pe_initial_state(TASK))
    print(f'Завдання: {TASK}')
    print(f'План: {result["plan"]}')
    for i, step_result in enumerate(result['completed_steps'], 1):
        print(f'Крок {i}: {step_result}')
    print(f'Фінальна відповідь: {result["response"]}')
    print(f'Переплановувань: {result["replan_count"]}')
    logger.save('trajectory_plan_execute.json')
