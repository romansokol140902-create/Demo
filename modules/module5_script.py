import pandas as pd

# Загрузка аналитических данных из Приложения 4
sessions = pd.read_csv("Sessions_analytics.csv")
orders = pd.read_csv("Orders_analytics.csv")
items = pd.read_csv("Order_items_analytics.csv")
models = pd.read_csv("Shoe_models_analytics.csv")

# Определяем столбцы с датой/временем и приводим их к формату datetime
sess_date_col = [c for c in sessions.columns if "time" in c or "date" in c][0]
ord_date_col = [c for c in orders.columns if "time" in c or "date" in c][0]
sessions[sess_date_col] = pd.to_datetime(sessions[sess_date_col])
orders[ord_date_col] = pd.to_datetime(orders[ord_date_col])

# Фильтруем данные за период с 1 января по 31 марта 2026 года и статус completed
start_dt = pd.Timestamp("2026-01-01")
end_dt = pd.Timestamp("2026-03-31 23:59:59")

sess_q1 = sessions[(sessions[sess_date_col] >= start_dt) & (sessions[sess_date_col] <= end_dt)].copy()
ord_q1 = orders[
    (orders[ord_date_col] >= start_dt)
    & (orders[ord_date_col] <= end_dt)
    & (orders["status"] == "completed")
].copy()

# 5.1 Конверсия в покупку по device_type
total_users_dev = sess_q1.groupby("device_type")["user_id"].nunique()
ord_with_dev = ord_q1.merge(
    sess_q1[["session_id", "device_type"]].drop_duplicates(),
    on="session_id",
    how="left",
)
buyers_dev = ord_with_dev.groupby("device_type")["user_id"].nunique()
conv = (buyers_dev / total_users_dev).fillna(0)
print("5.1 Максимальная конверсия у device_type:", conv.idxmax())

# 5.2 Медианное время до первой покупки в минутах (не позднее 7 суток)
first_sess = sess_q1.groupby("user_id")[sess_date_col].min().reset_index(name="first_visit")
first_ord = ord_q1.groupby("user_id")[ord_date_col].min().reset_index(name="first_buy")
merged_time = first_sess.merge(first_ord, on="user_id")
diff_minutes = (merged_time["first_buy"] - merged_time["first_visit"]).dt.total_seconds() / 60.0
valid_minutes = diff_minutes[(diff_minutes >= 0) & (diff_minutes <= 7 * 24 * 60)]
print("5.2 Медианное время до первой покупки (мин):", round(valid_minutes.median(), 2))

# 5.3 Удержание (Retention) в феврале 2026 по traffic_source
sess_sorted = sess_q1.sort_values(sess_date_col)
first_touch = sess_sorted.groupby("user_id").first().reset_index()
jan_users = first_touch[first_touch[sess_date_col].dt.month == 1][["user_id", "traffic_source"]]
feb_visitors = set(sess_q1[sess_q1[sess_date_col].dt.month == 2]["user_id"].unique())
jan_users["returned_feb"] = jan_users["user_id"].isin(feb_visitors)
retention = jan_users.groupby("traffic_source")["returned_feb"].mean()
print("5.3 Канал с максимальным удержанием:", retention.idxmax())

# 5.4 Количество завершённых заказов без выбросов по стоимости (метод IQR)
completed_items = items.merge(ord_q1[["order_id"]], on="order_id")
price_col = [c for c in completed_items.columns if "price" in c][0]
if "discount_percent" in completed_items.columns and "final" not in price_col:
    completed_items["row_sum"] = (
        completed_items["quantity"]
        * completed_items[price_col]
        * (1 - completed_items["discount_percent"] / 100.0)
    )
else:
    completed_items["row_sum"] = completed_items["quantity"] * completed_items[price_col]

order_totals = completed_items.groupby("order_id")["row_sum"].sum()
q1 = order_totals.quantile(0.25)
q3 = order_totals.quantile(0.75)
iqr = q3 - q1
clean_orders = order_totals[(order_totals >= q1 - 1.5 * iqr) & (order_totals <= q3 + 1.5 * iqr)]
print("5.4 Количество заказов без выбросов:", len(clean_orders))

# 5.5 Коэффициент корреляции Пирсона между discount_percent и quantity
corr_val = completed_items["discount_percent"].corr(completed_items["quantity"])
print("5.5 Корреляция Пирсона:", f"{corr_val:.3f}")

# 5.6 Категория обуви с наибольшим количеством проданных пар
model_key = [c for c in models.columns if "id" in c][0]
items_with_cat = completed_items.merge(models[[model_key, "category"]], on=model_key, how="left")
cat_qty = items_with_cat.groupby("category")["quantity"].sum()
print("5.6 Лидирующая категория:", cat_qty.idxmax())