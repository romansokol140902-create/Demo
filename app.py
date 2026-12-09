"""
Графическое приложение «Чудо Обувь» (PySide6):
авторизация по логину или в режиме гостя, отображение каталога с расчётом скидок,
подсветкой критических остатков, фильтрацией, поиском и сортировкой в реальном времени.
"""

import os
import sys
from PySide6.QtCore import QFile, Qt
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QMessageBox
import db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(BASE_DIR, "ui")
RES_DIR = os.path.join(BASE_DIR, "resources")

# Единая таблица стилей по руководству заказчика (шрифт Calibri и цвета #FFFFFF, #D2F6E7, #70B2AF)
APP_CSS = """
QWidget { font-family: "Calibri"; font-size: 11pt; background: #FFFFFF; color: #222; }
QFrame#header_frame, QFrame#filter_frame { background: #D2F6E7; border-radius: 6px; }
QFrame#header_frame QLabel, QFrame#filter_frame QLabel { background: transparent; }
QPushButton { background: #D2F6E7; border: 1px solid #70B2AF; border-radius: 4px; padding: 5px 10px; }
QPushButton#login_btn { background: #70B2AF; color: #FFFFFF; font-weight: bold; }
"""


def load_ui(filename, parent=None):
    """Загружает .ui-форму из папки ui/ и назначает окну иконку компании."""
    path = os.path.join(UI_DIR, filename)
    ui_file = QFile(path)
    if not ui_file.open(QFile.ReadOnly):
        raise RuntimeError(f"Не удалось открыть файл интерфейса: {path}")
    widget = QUiLoader().load(ui_file, parent)
    ui_file.close()
    icon_path = os.path.join(RES_DIR, "Чудо Обувь.ico")
    if os.path.isfile(icon_path):
        widget.setWindowIcon(QIcon(icon_path))
    return widget


def set_img(label, fname, width, height):
    """
    Масштабирует изображение с сохранением пропорций (Qt.KeepAspectRatio)
    и выравнивает его по центру; при отсутствии файла подставляет picture.png.
    """
    path = os.path.join(RES_DIR, fname or "")
    if not os.path.isfile(path):
        path = os.path.join(RES_DIR, "picture.png")
    pix = QPixmap(path)
    if not pix.isNull():
        scaled = pix.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        label.setAlignment(Qt.AlignCenter)
        label.setPixmap(scaled)


def fmt_fio(user):
    """Формирует строку ФИО пользователя, корректно обрабатывая отсутствие отчества."""
    if not user:
        return "Гость"
    middle = user.get("middle_name") or ""
    return f"{user['last_name']} {user['first_name']} {middle}".strip()


class ShoeApp:
    """Контроллер окон и логики работы приложения «Чудо Обувь»."""

    def __init__(self):
        self.user = None
        self.products = []
        self.login_win = load_ui("login.ui")
        self.login_win.setWindowTitle("Чудо Обувь — Вход в систему")
        set_img(self.login_win.logo_lbl, "Чудо Обувь.png", 140, 90)

        # Подключаем вход как по кнопке, так и по нажатию Enter в поле логина
        self.login_win.login_btn.clicked.connect(self.do_login)
        self.login_win.login_edit.returnPressed.connect(self.do_login)
        self.login_win.guest_btn.clicked.connect(self.do_guest)
        self.login_win.show()

    def do_guest(self):
        """Открывает каталог в режиме неавторизованного пользователя (гостя)."""
        self.open_catalog(None)

    def do_login(self):
        """Проверяет введённый логин, обрабатывает ошибки БД и выполняет вход в систему."""
        login = self.login_win.login_edit.text().strip()

        # Запрещаем пустой ввод и пробелы внутри логина до обращения к базе данных
        if not login or " " in login:
            QMessageBox.warning(
                self.login_win,
                "Некорректный логин",
                "Введите логин без пробелов (например, isivanov) или нажмите «Войти как гость».",
            )
            return

        # Защищаем обращение к SQLite от аварийного завершения при отсутствии/блокировке файла БД
        try:
            user = db.get_user(login)
        except Exception as err:
            QMessageBox.critical(
                self.login_win,
                "Ошибка базы данных",
                f"Не удалось выполнить поиск пользователя:\n{err}",
            )
            return

        if not user:
            QMessageBox.warning(
                self.login_win,
                "Пользователь не найден",
                f"Логин «{login}» отсутствует в базе. Проверьте написание и повторите попытку.",
            )
            return

        QMessageBox.information(
            self.login_win,
            "Успешный вход",
            f"Добро пожаловать, {fmt_fio(user)} ({user['role_name']})!",
        )
        self.open_catalog(user)

    def open_catalog(self, user):
        """Инициализирует главное окно каталога с учётом прав доступа пользователя."""
        self.user = user
        self.login_win.hide()
        win = load_ui("catalog.ui")
        self.cat_win = win
        win.setWindowTitle("Чудо Обувь — Каталог обуви")
        set_img(win.logo_lbl, "Чудо Обувь.png", 90, 60)

        is_auth = user is not None
        if is_auth:
            win.fio_lbl.setText(f"{fmt_fio(user)} ({user['role_name']})")
        else:
            win.fio_lbl.setText("Гость")

        # Поиск, фильтрация и сортировка доступны только авторизованным пользователям
        win.filter_frame.setVisible(is_auth)

        try:
            categories = db.get_categories()
            self.products = db.get_catalog()
        except Exception as err:
            QMessageBox.critical(win, "Ошибка загрузки каталога", str(err))
            categories = []
            self.products = []

        # Первым пунктом списка всегда идёт сброс фильтрации
        win.cat_combo.addItem("Все категории")
        for cat in categories:
            win.cat_combo.addItem(cat)

        win.sort_combo.addItems([
            "Без сортировки",
            "Цена: по возрастанию",
            "Цена: по убыванию",
        ])

        # Обновляем список карточек мгновенно при любом изменении условий отбора
        win.search_edit.textChanged.connect(self.render_catalog)
        win.cat_combo.currentIndexChanged.connect(self.render_catalog)
        win.sort_combo.currentIndexChanged.connect(self.render_catalog)
        win.logout_btn.clicked.connect(self.logout)

        self.render_catalog()
        win.show()

    def logout(self):
        """Запрашивает подтверждение выхода и возвращает пользователя на экран авторизации."""
        answer = QMessageBox.question(
            self.cat_win,
            "Выход из аккаунта",
            "Вернуться на экран авторизации?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.cat_win.close()
        self.login_win.login_edit.clear()
        self.login_win.show()

    def render_catalog(self):
        """Фильтрует, сортирует и перерисовывает карточки моделей обуви в области прокрутки."""
        layout = self.cat_win.cards_layout

        # Удаляем старые виджеты карточек и пружинку перед повторной отрисовкой списка
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        items = list(self.products)
        if self.user:
            # 1. Фильтрация по выбранной категории
            cat = self.cat_win.cat_combo.currentText()
            if cat != "Все категории":
                items = [p for p in items if p["category"] == cat]

            # 2. Поиск по наименованию и описанию без учёта регистра
            query = self.cat_win.search_edit.text().strip().lower()
            if query:
                items = [
                    p for p in items
                    if query in p["product_name"].lower()
                    or query in (p["description"] or "").lower()
                ]

            # 3. Сортировка по итоговой цене с сохранением направления при смене фильтра
            sort_idx = self.cat_win.sort_combo.currentIndex()
            if sort_idx == 1:
                items.sort(key=lambda p: p["final_price"])
            elif sort_idx == 2:
                items.sort(key=lambda p: p["final_price"], reverse=True)

        for prod in items:
            card = load_ui("card.ui")
            set_img(card.img_lbl, prod["image_path"], 110, 90)
            card.cat_lbl.setText(f"Категория: {prod['category']}")
            card.qty_lbl.setText(f"Количество: {prod['total_qty']} пар")
            card.comp_lbl.setText(f"Состав: {prod['composition']}")
            card.title_lbl.setText(f"{prod['manufacturer']} | {prod['product_name']}")

            if prod["has_discount"]:
                price_text = f"Цена: {prod['final_price']:.2f} руб. (скидка 25%)"
            else:
                price_text = f"Цена: {prod['final_price']:.2f} руб."
            card.price_lbl.setText(price_text)

            # Модели с суммарным остатком <= 3 подсвечиваются светло-красным цветом #ff8080
            bg = "#ff8080" if prod["total_qty"] <= 3 else "#FFFFFF"
            card.setStyleSheet(
                f"QFrame#card_frame {{ background: {bg}; border: 1px solid #70B2AF; border-radius: 6px; }}"
                "QFrame#card_frame QLabel { background: transparent; }"
            )
            layout.addWidget(card)

        # Пружинка внизу прижимает карточки к верхнему краю, если найдено мало моделей
        layout.addStretch()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Calibri", 11))
    app.setStyleSheet(APP_CSS)
    window = ShoeApp()
    sys.exit(app.exec())