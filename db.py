"""
Модуль доступа к базе данных SQLite для приложения «Чудо Обувь»:
авторизация пользователей, загрузка категорий и расчёт итоговых цен каталога.
"""

import os
import sqlite3
from datetime import date, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chudo_obuv.db")


def connect():
    """Открывает соединение с SQLite с доступом к колонкам по имени и проверкой внешних ключей."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def select_all(sql, params=()):
    """Выполняет SELECT-запрос и преобразует строки результата в список словарей."""
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            result.append(dict(row))
        return result


def select_one(sql, params=()):
    """Возвращает одну запись в виде словаря или None, если ничего не найдено."""
    with connect() as conn:
        row = conn.execute(sql, params).fetchone()
        if row is None:
            return None
        return dict(row)


def get_prev_month_bounds():
    """
    Вычисляет первую и последнюю даты предыдущего календарного месяца
    (корректно обрабатывает переход через границу года, например с января на декабрь).
    """
    today = date.today()
    first_curr = date(today.year, today.month, 1)
    prev_end = first_curr - timedelta(days=1)
    prev_start = date(prev_end.year, prev_end.month, 1)
    return prev_start.isoformat(), prev_end.isoformat()


def get_user(login):
    """Ищет пользователя по логину и подтягивает наименование его роли."""
    sql = """
        SELECT u.*, r.role_name
        FROM users u
        JOIN roles r ON r.role_id = u.role_id
        WHERE u.login = ?
    """
    return select_one(sql, (login.strip(),))


def get_categories():
    """Возвращает отсортированный список уникальных категорий обуви для выпадающего фильтра."""
    rows = select_all("SELECT DISTINCT category FROM products ORDER BY category")
    categories = []
    for row in rows:
        categories.append(row["category"])
    return categories


def get_catalog():
    """
    Загружает каталог моделей с суммарным остатком по всем размерам
    и рассчитывает скидку 25% для моделей без заказов за прошлый календарный месяц.
    """
    p_start, p_end = get_prev_month_bounds()

    # Определяем ID моделей, которые заказывались в прошлом календарном месяце
    ordered_rows = select_all(
        """
        SELECT DISTINCT oi.product_id
        FROM order_items oi
        JOIN orders o ON o.order_id = oi.order_id
        WHERE o.order_date BETWEEN ? AND ?
        """,
        (p_start, p_end),
    )
    ordered_ids = set()
    for row in ordered_rows:
        ordered_ids.add(row["product_id"])

    # LEFT JOIN + COALESCE гарантируют, что модели с нулевым остатком не пропадут из каталога
    items = select_all(
        """
        SELECT p.*, COALESCE(SUM(s.quantity_available), 0) AS total_qty
        FROM products p
        LEFT JOIN stock_items s ON s.product_id = p.product_id
        GROUP BY p.product_id
        ORDER BY p.product_id
        """
    )

    # Применяем скидку 25% только к товарам, отсутствующим в заказах прошлого месяца
    for item in items:
        has_discount = item["product_id"] not in ordered_ids
        item["has_discount"] = has_discount
        if has_discount:
            item["final_price"] = round(float(item["price"]) * 0.75, 2)
        else:
            item["final_price"] = round(float(item["price"]), 2)
    return items