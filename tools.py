import json
import re
import uuid
from typing import Literal

from data import INGREDIENTS, OUT_OF_STOCK, RECIPES, SUBSTITUTES
from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator


# Спільна перевірка для схем: відхиляє інгредієнти, яких немає в базі
def check_ingredient(name: str) -> str:
    name = name.strip().lower()
    if name not in INGREDIENTS:
        raise ValueError(
            f'Невідомий інгредієнт {name}. Допустимі: {", ".join(INGREDIENTS)}'
        )
    return name


class IngredientAmount(BaseModel):
    """Інгредієнт і його вага."""

    name: str = Field(description=f'назва інгредієнта: одна з {", ".join(INGREDIENTS)}')
    grams: float = Field(gt=0, le=10000, description='вага в грамах, більше 0')

    @field_validator('name')
    @classmethod
    def validate_name(cls, v: str) -> str:
        return check_ingredient(v)


class RecipeSearchInput(BaseModel):
    """Параметри для recipe_search."""

    ingredients: list[str] = Field(
        default=[],
        description='інгредієнти, які мають бути у страві; порожній список - будь-які',
    )
    diet_type: Literal['any', 'vegetarian', 'vegan', 'gluten_free'] = Field(
        default='any', description='тип дієти: any, vegetarian, vegan або gluten_free'
    )
    max_time_min: int = Field(
        default=60, ge=5, le=240, description='максимальний час приготування в хвилинах'
    )

    @field_validator('ingredients')
    @classmethod
    def validate_ingredients(cls, v: list[str]) -> list[str]:
        return [check_ingredient(name) for name in v]


class NutritionInput(BaseModel):
    """Параметри для nutrition_calc."""

    ingredients_with_grams: list[IngredientAmount] = Field(
        min_length=1, description='інгредієнти з вагою в грамах'
    )


class ScaleRecipeInput(BaseModel):
    """Параметри для scale_recipe."""

    recipe_id: str = Field(description=f'id рецепта: один з {", ".join(RECIPES)}')
    target_servings: int = Field(ge=1, le=50, description='кількість порцій від 1 до 50')

    @field_validator('recipe_id')
    @classmethod
    def validate_recipe_id(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in RECIPES:
            raise ValueError(f'Невідомий рецепт {v}. Допустимі: {", ".join(RECIPES)}')
        return v


class SubstituteInput(BaseModel):
    """Параметри для ingredient_substitute."""

    ingredient: str = Field(description='інгредієнт, який треба замінити')
    reason: Literal['vegetarian', 'vegan', 'gluten_free', 'unavailable'] = Field(
        description='причина заміни: vegetarian, vegan, gluten_free або unavailable'
    )

    @field_validator('ingredient')
    @classmethod
    def validate_ingredient(cls, v: str) -> str:
        return check_ingredient(v)


class CostInput(BaseModel):
    """Параметри для cost_estimate."""

    ingredients_list: list[IngredientAmount] = Field(
        min_length=1, description='інгредієнти з вагою в грамах'
    )


class OrderDeliveryInput(BaseModel):
    """Параметри для order_delivery."""

    items: list[IngredientAmount] = Field(min_length=1, description='продукти з вагою в грамах')
    address: str = Field(min_length=5, max_length=200, description='адреса доставки')
    time_slot: str = Field(description='час доставки у форматі HH:MM-HH:MM, наприклад 18:00-19:00')

    @field_validator('time_slot')
    @classmethod
    def validate_time_slot(cls, v: str) -> str:
        v = v.strip()
        # Години 00-23, хвилини 00-59
        match = re.fullmatch(r'([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)', v)
        if not match:
            raise ValueError('time_slot має бути у форматі HH:MM-HH:MM, наприклад 18:00-19:00')
        start, end = v.split('-')
        if start >= end:
            raise ValueError('Початок time_slot має бути раніше за кінець')
        return v


def calc_cost(items: list[IngredientAmount]) -> float:
    return round(sum(INGREDIENTS[i.name]['price_per_kg'] * i.grams / 1000 for i in items), 2)


@tool(args_schema=RecipeSearchInput)
def recipe_search(
    ingredients: list[str] = [], diet_type: str = 'any', max_time_min: int = 60
) -> str:
    """Шукає рецепти за інгредієнтами, типом дієти та часом приготування.

    Використовуйте цей інструмент, коли потрібно знайти страви, які можна
    приготувати з певних продуктів або для певної дієти.

    Args:
        ingredients: інгредієнти, які мають бути у страві.
        diet_type: any, vegetarian, vegan або gluten_free.
        max_time_min: максимальний час приготування в хвилинах.

    Returns:
        JSON з полями status та recipes.
    """
    try:
        recipes = []
        for recipe_id, recipe in RECIPES.items():
            if diet_type != 'any' and diet_type not in recipe['diets']:
                continue
            if recipe['time_min'] > max_time_min:
                continue
            # Пропускаємо рецепт, якщо в ньому немає жодного із запитаних інгредієнтів
            if ingredients and not set(ingredients) & set(recipe['ingredients']):
                continue
            recipes.append({'recipe_id': recipe_id, **recipe})
        if not recipes:
            return json.dumps(
                {'status': 'error', 'error': 'Рецептів за цими умовами не знайдено'},
                ensure_ascii=False,
            )
        return json.dumps({'status': 'ok', 'recipes': recipes}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


@tool(args_schema=NutritionInput)
def nutrition_calc(ingredients_with_grams: list[IngredientAmount]) -> str:
    """Рахує КБЖВ (калорії, білки, жири, вуглеводи) для списку інгредієнтів.

    Використовуйте цей інструмент, коли потрібно знати поживну цінність
    страви або набору продуктів.

    Args:
        ingredients_with_grams: інгредієнти з вагою в грамах.

    Returns:
        JSON з полями status та data (kcal, protein, fat, carbs).
    """
    try:
        totals = {'kcal': 0.0, 'protein': 0.0, 'fat': 0.0, 'carbs': 0.0}
        for item in ingredients_with_grams:
            item = IngredientAmount.model_validate(item)
            for key in totals:
                totals[key] += INGREDIENTS[item.name][key] * item.grams / 100
        data = {key: round(value, 1) for key, value in totals.items()}
        return json.dumps({'status': 'ok', 'data': data}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


@tool(args_schema=ScaleRecipeInput)
def scale_recipe(recipe_id: str, target_servings: int) -> str:
    """Перераховує вагу інгредієнтів рецепта на іншу кількість порцій.

    Використовуйте цей інструмент, коли рецепт треба приготувати
    на більшу або меншу кількість людей.

    Args:
        recipe_id: id рецепта (r1, r2, ...).
        target_servings: потрібна кількість порцій.

    Returns:
        JSON з полями status та data (назва, порції, інгредієнти в грамах).
    """
    try:
        recipe = RECIPES[recipe_id]
        # У скільки разів змінити вагу інгредієнтів
        factor = target_servings / recipe['servings']
        ingredients = {
            name: round(grams * factor) for name, grams in recipe['ingredients'].items()
        }
        data = {
            'recipe_id': recipe_id,
            'name': recipe['name'],
            'servings': target_servings,
            'ingredients': ingredients,
        }
        return json.dumps({'status': 'ok', 'data': data}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


@tool(args_schema=SubstituteInput)
def ingredient_substitute(ingredient: str, reason: str) -> str:
    """Пропонує заміну інгредієнта.

    Використовуйте цей інструмент, коли інгредієнт не підходить під дієту
    (vegetarian, vegan, gluten_free) або його немає в наявності (unavailable).

    Args:
        ingredient: інгредієнт, який треба замінити.
        reason: vegetarian, vegan, gluten_free або unavailable.

    Returns:
        JSON з полями status та data (інгредієнт і заміна).
    """
    try:
        substitute = SUBSTITUTES.get(ingredient, {}).get(reason)
        if substitute is None:
            return json.dumps(
                {'status': 'error', 'error': f'Заміни для {ingredient} ({reason}) немає'},
                ensure_ascii=False,
            )
        data = {'ingredient': ingredient, 'reason': reason, 'substitute': substitute}
        return json.dumps({'status': 'ok', 'data': data}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


@tool(args_schema=CostInput)
def cost_estimate(ingredients_list: list[IngredientAmount]) -> str:
    """Оцінює вартість інгредієнтів у гривнях.

    Використовуйте цей інструмент, коли потрібно порахувати бюджет
    страви або всього меню.

    Args:
        ingredients_list: інгредієнти з вагою в грамах.

    Returns:
        JSON з полями status та data (total_uah) або error, якщо інгредієнта немає в наявності.
    """
    try:
        items = [IngredientAmount.model_validate(item) for item in ingredients_list]
        missing = [item.name for item in items if item.name in OUT_OF_STOCK]
        if missing:
            return json.dumps(
                {'status': 'error', 'error': f'Немає в наявності: {", ".join(missing)}'},
                ensure_ascii=False,
            )
        return json.dumps(
            {'status': 'ok', 'data': {'total_uah': calc_cost(items)}}, ensure_ascii=False
        )
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


@tool(args_schema=OrderDeliveryInput)
def order_delivery(items: list[IngredientAmount], address: str, time_slot: str) -> str:
    """Замовляє доставку продуктів з оплатою (РИЗИКОВА ДІЯ - потребує підтвердження).

    Використовуйте цей інструмент, коли користувач просить замовити продукти.

    Args:
        items: продукти з вагою в грамах.
        address: адреса доставки.
        time_slot: час доставки у форматі HH:MM-HH:MM.

    Returns:
        JSON з полями status та data (номер замовлення, сума).
    """
    try:
        items = [IngredientAmount.model_validate(item) for item in items]
        missing = [item.name for item in items if item.name in OUT_OF_STOCK]
        if missing:
            return json.dumps(
                {'status': 'error', 'error': f'Немає в наявності: {", ".join(missing)}'},
                ensure_ascii=False,
            )
        data = {
            'order_id': f'ORD-{uuid.uuid4().hex[:8]}',
            'address': address,
            'time_slot': time_slot,
            'total_uah': calc_cost(items),
        }
        return json.dumps({'status': 'ok', 'data': data}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'status': 'error', 'error': str(e)}, ensure_ascii=False)


# order_delivery сюди не входить: це ризикова дія, потрібне підтвердження людини
safe_tools = [recipe_search, nutrition_calc, scale_recipe, ingredient_substitute, cost_estimate]
