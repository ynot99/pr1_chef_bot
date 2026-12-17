# Рецепти: ключ - id, ingredients - грами на всі порції (servings)
RECIPES = {
    'r1': {
        'name': 'Курка з рисом',
        'time_min': 35,
        'servings': 2,
        'diets': ['gluten_free'],
        'ingredients': {'курка': 300, 'рис': 150, 'морква': 100, 'олія': 20},
    },
    'r2': {
        'name': 'Овочеве рагу',
        'time_min': 45,
        'servings': 2,
        'diets': ['vegetarian', 'vegan', 'gluten_free'],
        'ingredients': {'картопля': 400, 'помідори': 200, 'морква': 150, 'цибуля': 100, 'олія': 20},
    },
    'r3': {
        'name': 'Макарони з сиром',
        'time_min': 25,
        'servings': 2,
        'diets': ['vegetarian'],
        'ingredients': {'макарони': 200, 'помідори': 300, 'сир': 60, 'олія': 15},
    },
    'r4': {
        'name': 'Омлет з овочами',
        'time_min': 15,
        'servings': 2,
        'diets': ['vegetarian', 'gluten_free'],
        'ingredients': {'яйця': 240, 'помідори': 100, 'сир': 40, 'олія': 10},
    },
    'r5': {
        'name': 'Гречка з грибами',
        'time_min': 30,
        'servings': 2,
        'diets': ['vegetarian', 'vegan', 'gluten_free'],
        'ingredients': {'гречка': 150, 'печериці': 250, 'цибуля': 100, 'олія': 20},
    },
    'r6': {
        'name': 'Суп із сочевиці',
        'time_min': 40,
        'servings': 2,
        'diets': ['vegetarian', 'vegan', 'gluten_free'],
        'ingredients': {'сочевиця': 150, 'помідори': 200, 'морква': 100, 'цибуля': 100, 'олія': 15},
    },
    'r7': {
        'name': 'Грецький салат',
        'time_min': 15,
        'servings': 2,
        'diets': ['vegetarian', 'gluten_free'],
        'ingredients': {'помідори': 300, 'огірки': 200, 'фета': 100, 'олія': 20},
    },
    'r8': {
        'name': 'Риба з картоплею',
        'time_min': 40,
        'servings': 2,
        'diets': ['gluten_free'],
        'ingredients': {'риба': 350, 'картопля': 400, 'олія': 20},
    },
}

# КБЖВ на 100 г продукту, price_per_kg - ціна в грн за 1 кг
INGREDIENTS = {
    'курка': {'kcal': 113, 'protein': 23.6, 'fat': 1.9, 'carbs': 0.4, 'price_per_kg': 220},
    'риба': {'kcal': 86, 'protein': 16.6, 'fat': 2.2, 'carbs': 0, 'price_per_kg': 260},
    'яйця': {'kcal': 157, 'protein': 12.7, 'fat': 11.5, 'carbs': 0.7, 'price_per_kg': 115},
    'сир': {'kcal': 350, 'protein': 24, 'fat': 28, 'carbs': 0, 'price_per_kg': 450},
    'фета': {'kcal': 264, 'protein': 14, 'fat': 21, 'carbs': 4, 'price_per_kg': 420},
    'тофу': {'kcal': 76, 'protein': 8, 'fat': 4.8, 'carbs': 1.9, 'price_per_kg': 250},
    'рис': {'kcal': 344, 'protein': 6.7, 'fat': 0.7, 'carbs': 79, 'price_per_kg': 60},
    'гречка': {'kcal': 313, 'protein': 12.6, 'fat': 3.3, 'carbs': 62, 'price_per_kg': 60},
    'макарони': {'kcal': 344, 'protein': 10.4, 'fat': 1.1, 'carbs': 71.5, 'price_per_kg': 55},
    'сочевиця': {'kcal': 295, 'protein': 24, 'fat': 1.5, 'carbs': 46, 'price_per_kg': 90},
    'картопля': {'kcal': 77, 'protein': 2, 'fat': 0.4, 'carbs': 16.3, 'price_per_kg': 20},
    'морква': {'kcal': 35, 'protein': 1.3, 'fat': 0.1, 'carbs': 6.9, 'price_per_kg': 20},
    'цибуля': {'kcal': 41, 'protein': 1.4, 'fat': 0.2, 'carbs': 8.2, 'price_per_kg': 20},
    'помідори': {'kcal': 20, 'protein': 1.1, 'fat': 0.2, 'carbs': 3.7, 'price_per_kg': 80},
    'огірки': {'kcal': 14, 'protein': 0.8, 'fat': 0.1, 'carbs': 2.5, 'price_per_kg': 80},
    'печериці': {'kcal': 27, 'protein': 4.3, 'fat': 1, 'carbs': 0.1, 'price_per_kg': 110},
    'олія': {'kcal': 899, 'protein': 0, 'fat': 99.9, 'carbs': 0, 'price_per_kg': 70},
}

# Заміни: інгредієнт -> причина -> на що замінити
SUBSTITUTES = {
    'макарони': {'gluten_free': 'рис'},
    'курка': {'vegetarian': 'сочевиця', 'vegan': 'сочевиця'},
    'риба': {'vegetarian': 'сочевиця', 'vegan': 'сочевиця', 'unavailable': 'курка'},
    'яйця': {'vegan': 'тофу'},
    'сир': {'vegan': 'тофу'},
    'фета': {'vegan': 'тофу', 'unavailable': 'сир'},
}

# Продукти, яких немає в наявності (для них cost_estimate поверне помилку)
OUT_OF_STOCK = {'риба'}
