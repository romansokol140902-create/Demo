"""
Скрипт первичного импорта данных из Excel-файлов заказчика в SQLite (3НФ)
и генерации SQL-дампов для SQLite (database.sql) и MySQL (database_mysql.sql).
"""

import os
import sqlite3
from datetime import datetime
import openpyxl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chudo_obuv.db")
DUMP_PATH = os.path.join(BASE_DIR, "database.sql")
MYSQL_DUMP_PATH = os.path.join(BASE_DIR, "database_mysql.sql")
IMPORT_DIR = os.path.join(BASE_DIR, "import_files")


def clean(val):
    """Очищает значение ячейки от неразрывных пробелов Excel (\xa0) и лишних отступов."""
    if val is None:
        return ""
    return str(val).replace("\xa0", " ").strip()


def read_excel(filename):
    """Читает активный лист Excel (только вычисленные значения) и возвращает список словарей."""
    path = os.path.join(IMPORT_DIR, filename)
    # data_only=True гарантирует чтение итоговых значений вместо формул
    wb = openpyxl.load_workbook(path, data_only=True)
    rows = list(wb.active.iter_rows(values_only=True))
    headers = [clean(col) for col in rows[0]]
    result = []
    for row in rows[1:]:
        # Пропускаем пустые строки в конце таблицы Excel
        if any(row):
            result.append(dict(zip(headers, row)))
    return result


def get_product_id(products, name, maker):
    """
    Находит ID модели обуви по производителю и началу наименования.
    В файлах остатков и заказов названия могут быть короче полного имени в справочнике.
    """
    name = clean(name)
    maker = clean(maker)
    for pid, pname, pmaker in products:
        if pmaker == maker and pname.startswith(name):
            return pid
    raise ValueError(f"Товар не найден в справочнике: {name} ({maker})")


def run_import():
    """Создаёт структуру БД в 3-й нормальной форме, загружает данные и сохраняет дампы."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()

    # Удаляем таблицы в обратном порядке зависимостей, чтобы не нарушать внешние ключи
    cur.executescript("""
        DROP TABLE IF EXISTS order_items;
        DROP TABLE IF EXISTS orders;
        DROP TABLE IF EXISTS stock_items;
        DROP TABLE IF EXISTS sizes;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS roles;

        CREATE TABLE roles (
            role_id INTEGER PRIMARY KEY AUTOINCREMENT,
            role_name VARCHAR(50) NOT NULL UNIQUE
        );
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            last_name VARCHAR(100) NOT NULL,
            first_name VARCHAR(100) NOT NULL,
            middle_name VARCHAR(100),
            login VARCHAR(100) NOT NULL UNIQUE,
            role_id INTEGER NOT NULL REFERENCES roles(role_id)
        );
        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY AUTOINCREMENT,
            category VARCHAR(100) NOT NULL,
            subcategory VARCHAR(100) NOT NULL,
            image_path VARCHAR(255),
            product_name VARCHAR(255) NOT NULL,
            manufacturer VARCHAR(150) NOT NULL,
            description TEXT,
            composition TEXT,
            price NUMERIC(10, 2) NOT NULL
        );
        CREATE TABLE sizes (
            size_id INTEGER PRIMARY KEY AUTOINCREMENT,
            size_value NUMERIC(4, 1) NOT NULL UNIQUE
        );
        CREATE TABLE stock_items (
            stock_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(product_id),
            size_id INTEGER NOT NULL REFERENCES sizes(size_id),
            quantity_available INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_date DATE NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(user_id)
        );
        CREATE TABLE order_items (
            order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(product_id),
            size_id INTEGER NOT NULL REFERENCES sizes(size_id),
            quantity INTEGER NOT NULL,
            price NUMERIC(10, 2) NOT NULL
        );
    """)

    # 1. Импорт справочника ролей и пользователей
    users_rows = read_excel("Users_import.xlsx")
    for row in users_rows:
        cur.execute("INSERT OR IGNORE INTO roles (role_name) VALUES (?)", (clean(row["Роль"]),))

    # Кэшируем соответствие «название роли -> role_id» для быстрой вставки пользователей
    roles = dict(cur.execute("SELECT role_name, role_id FROM roles").fetchall())
    for row in users_rows:
        # В исходном файле заказчика допущена опечатка в заголовке столбца ('Отчетсво')
        middle = clean(row.get("Отчетсво") or row.get("Отчество"))
        cur.execute(
            "INSERT INTO users (last_name, first_name, middle_name, login, role_id) VALUES (?, ?, ?, ?, ?)",
            (clean(row["Фамилия"]), clean(row["Имя"]), middle, clean(row["Логин"]), roles[clean(row["Роль"])]),
        )

    # 2. Импорт справочника размеров обуви
    for row in read_excel("Sizes_import.xlsx"):
        cur.execute("INSERT OR IGNORE INTO sizes (size_value) VALUES (?)", (float(row["Размер"]),))
    sizes = {float(val): sid for val, sid in cur.execute("SELECT size_value, size_id FROM sizes")}

    # 3. Импорт моделей обуви
    for row in read_excel("Products_import.xlsx"):
        cur.execute(
            """INSERT INTO products
               (category, subcategory, image_path, product_name, manufacturer, description, composition, price)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                clean(row["Категория"]),
                clean(row["Подкатегория"]),
                clean(row["Изображение"]),
                clean(row["Наименование товара"]),
                clean(row["Производство"]),
                clean(row["Описание"]),
                clean(row["Состав"]),
                float(row["Цена"]),
            ),
        )
    products = cur.execute("SELECT product_id, product_name, manufacturer FROM products").fetchall()

    # 4. Импорт складских остатков (связка «модель + размер -> количество»)
    for row in read_excel("Stock_Items_import.xlsx"):
        pid = get_product_id(products, row["Наименование товара"], row["Производство"])
        sid = sizes[float(row["Размер"])]
        qty = int(row["Количество доступное для заказа"])
        cur.execute(
            "INSERT INTO stock_items (product_id, size_id, quantity_available) VALUES (?, ?, ?)",
            (pid, sid, qty),
        )

    # 5. Импорт заказов и их товарных позиций
    # Собираем словарь «ФИО -> user_id», так как в Orders_import.xlsx клиент указан одной строкой ФИО
    users_by_fio = {}
    for uid, ln, fn, mn in cur.execute("SELECT user_id, last_name, first_name, middle_name FROM users"):
        users_by_fio[f"{ln} {fn} {mn}".strip()] = uid

    # В Excel один заказ занимает несколько строк (по числу позиций) — создаём шапку заказа один раз
    created_orders = set()
    for row in read_excel("Orders_import.xlsx"):
        oid = int(row["Номер заказа"])
        if oid not in created_orders:
            raw_date = row["Дата заказа"]
            order_date = raw_date.strftime("%Y-%m-%d") if isinstance(raw_date, datetime) else clean(raw_date)[:10]
            uid = users_by_fio[clean(row["ФИО"])]
            cur.execute("INSERT INTO orders (order_id, order_date, user_id) VALUES (?, ?, ?)", (oid, order_date, uid))
            created_orders.add(oid)

        pid = get_product_id(products, row["Наименование товара"], row["Производство"])
        sid = sizes[float(row["Размер"])]
        cur.execute(
            "INSERT INTO order_items (order_id, product_id, size_id, quantity, price) VALUES (?, ?, ?, ?, ?)",
            (oid, pid, sid, int(row["Количество"]), float(row["Цена за единицу"])),
        )

    conn.commit()

    # Сохраняем стандартный SQL-дамп базы SQLite
    raw_dump = "\n".join(conn.iterdump())
    with open(DUMP_PATH, "w", encoding="utf-8") as sql_file:
        sql_file.write(raw_dump)

    # Адаптируем синтаксис дампа под MySQL / MariaDB (отключение проверки FK, AUTO_INCREMENT, обратные кавычки)
    mysql_sql = raw_dump.replace("BEGIN TRANSACTION;", "SET FOREIGN_KEY_CHECKS = 0;\nSTART TRANSACTION;")
    mysql_sql = mysql_sql.replace("COMMIT;", "SET FOREIGN_KEY_CHECKS = 1;\nCOMMIT;")
    mysql_sql = mysql_sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "INT PRIMARY KEY AUTO_INCREMENT")
    mysql_sql = mysql_sql.replace('"', "`")
    # Удаляем системную таблицу автоинкремента SQLite, которой нет в MySQL
    mysql_lines = [line for line in mysql_sql.splitlines() if "sqlite_sequence" not in line]
    with open(MYSQL_DUMP_PATH, "w", encoding="utf-8") as mysql_file:
        mysql_file.write("\n".join(mysql_lines))

    conn.close()


if __name__ == "__main__":
    run_import()