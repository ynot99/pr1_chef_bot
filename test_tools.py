import json
import os
import time

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError

# Gemini у тестах не викликається, але без ключа react_agent не імпортується
os.environ.setdefault('GOOGLE_API_KEY', 'test-key')

import react_agent
from tools import (
    CostInput,
    IngredientAmount,
    NutritionInput,
    OrderDeliveryInput,
    RecipeSearchInput,
    ScaleRecipeInput,
    SubstituteInput,
    cost_estimate,
    ingredient_substitute,
    nutrition_calc,
    order_delivery,
    recipe_search,
    scale_recipe,
)


# Схеми мають відхиляти неправильні параметри
class TestPydanticSchemas:
    def test_recipe_search_valid(self):
        inp = RecipeSearchInput(ingredients=['Гречка '], diet_type='vegan', max_time_min=30)
        assert inp.ingredients == ['гречка']

    def test_recipe_search_unknown_ingredient(self):
        with pytest.raises(ValidationError):
            RecipeSearchInput(ingredients=['ананас'])

    def test_recipe_search_invalid_diet(self):
        with pytest.raises(ValidationError):
            RecipeSearchInput(diet_type='keto')

    def test_recipe_search_negative_time(self):
        with pytest.raises(ValidationError):
            RecipeSearchInput(max_time_min=-10)

    def test_ingredient_zero_grams(self):
        with pytest.raises(ValidationError):
            IngredientAmount(name='рис', grams=0)

    def test_nutrition_empty_list(self):
        with pytest.raises(ValidationError):
            NutritionInput(ingredients_with_grams=[])

    def test_scale_recipe_negative_servings(self):
        with pytest.raises(ValidationError):
            ScaleRecipeInput(recipe_id='r1', target_servings=-2)

    def test_scale_recipe_unknown_id(self):
        with pytest.raises(ValidationError):
            ScaleRecipeInput(recipe_id='r99', target_servings=4)

    def test_substitute_invalid_reason(self):
        with pytest.raises(ValidationError):
            SubstituteInput(ingredient='курка', reason='taste')

    def test_cost_input_valid(self):
        inp = CostInput(ingredients_list=[{'name': 'рис', 'grams': 500}])
        assert inp.ingredients_list[0].grams == 500

    def test_order_delivery_bad_time_slot(self):
        with pytest.raises(ValidationError):
            OrderDeliveryInput(
                items=[{'name': 'рис', 'grams': 500}], address='вул. Хрещатик, 1', time_slot='вечір'
            )

    def test_order_delivery_reversed_time_slot(self):
        with pytest.raises(ValidationError):
            OrderDeliveryInput(
                items=[{'name': 'рис', 'grams': 500}],
                address='вул. Хрещатик, 1',
                time_slot='19:00-18:00',
            )


# Tools мають правильно рахувати і повертати status error, коли треба
class TestTools:
    def test_recipe_search_vegan(self):
        result = json.loads(recipe_search.invoke({'diet_type': 'vegan'}))
        assert result['status'] == 'ok'
        assert {r['recipe_id'] for r in result['recipes']} == {'r2', 'r5', 'r6'}

    def test_recipe_search_not_found(self):
        result = json.loads(recipe_search.invoke({'ingredients': ['риба'], 'diet_type': 'vegan'}))
        assert result['status'] == 'error'

    def test_nutrition_calc(self):
        result = json.loads(
            nutrition_calc.invoke({'ingredients_with_grams': [{'name': 'рис', 'grams': 200}]})
        )
        assert result['status'] == 'ok'
        assert result['data']['kcal'] == 688.0

    def test_scale_recipe(self):
        result = json.loads(scale_recipe.invoke({'recipe_id': 'r5', 'target_servings': 6}))
        assert result['status'] == 'ok'
        assert result['data']['ingredients']['гречка'] == 450

    def test_ingredient_substitute(self):
        result = json.loads(
            ingredient_substitute.invoke({'ingredient': 'макарони', 'reason': 'gluten_free'})
        )
        assert result['data']['substitute'] == 'рис'

    def test_ingredient_substitute_missing(self):
        result = json.loads(ingredient_substitute.invoke({'ingredient': 'рис', 'reason': 'vegan'}))
        assert result['status'] == 'error'

    def test_cost_estimate(self):
        result = json.loads(
            cost_estimate.invoke({'ingredients_list': [{'name': 'курка', 'grams': 500}]})
        )
        assert result['data']['total_uah'] == 110.0

    def test_cost_estimate_out_of_stock(self):
        result = json.loads(
            cost_estimate.invoke({'ingredients_list': [{'name': 'риба', 'grams': 500}]})
        )
        assert result['status'] == 'error'

    def test_order_delivery(self):
        result = json.loads(
            order_delivery.invoke(
                {
                    'items': [{'name': 'гречка', 'grams': 1000}],
                    'address': 'вул. Хрещатик, 1',
                    'time_slot': '18:00-19:00',
                }
            )
        )
        assert result['status'] == 'ok'
        assert result['data']['total_uah'] == 60.0


# Заглушка замість Gemini: повертає готові відповіді по черзі
class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)

    def invoke(self, messages):
        return self.responses.pop(0)


# Повний цикл ReAct і три захисти: ліміт кроків, таймаут, повтор
class TestReActCycle:
    def test_react_cycle(self, monkeypatch):
        tool_call = {'name': 'recipe_search', 'args': {'diet_type': 'vegan'}, 'id': 'call_1'}
        fake = FakeLLM(
            [AIMessage(content='', tool_calls=[tool_call]), AIMessage(content='Гречка з грибами')]
        )
        monkeypatch.setattr(react_agent, 'llm_with_tools', fake)

        result = react_agent.react_agent.invoke(react_agent.initial_state('Веганська страва?'))

        assert result['messages'][-1].text == 'Гречка з грибами'
        assert result['messages'][2].name == 'recipe_search'
        assert json.loads(result['messages'][2].text)['status'] == 'ok'
        assert result['step_count'] == 2

    def test_max_steps(self):
        state = react_agent.initial_state('x')
        state['step_count'] = react_agent.MAX_STEPS
        result = react_agent.guarded_agent_node(state)
        assert 'ліміт' in result['messages'][0].text

    def test_timeout(self):
        state = react_agent.initial_state('x')
        state['start_time'] = time.time() - react_agent.TIMEOUT_SEC - 1
        result = react_agent.guarded_agent_node(state)
        assert 'таймаут' in result['messages'][0].text

    def test_repeat_detection(self, monkeypatch):
        tool_call = {'name': 'recipe_search', 'args': {'diet_type': 'vegan'}, 'id': 'call_2'}
        monkeypatch.setattr(
            react_agent, 'llm_with_tools', FakeLLM([AIMessage(content='', tool_calls=[tool_call])])
        )
        state = react_agent.initial_state('x')
        state['last_tool_calls'] = [['recipe_search', json.dumps({'diet_type': 'vegan'})]]
        result = react_agent.guarded_agent_node(state)
        assert 'повторення' in result['messages'][0].text
