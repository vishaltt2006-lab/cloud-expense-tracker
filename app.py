import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pymysql
from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, jsonify,
    redirect, url_for, flash
)
from flask_login import (
    LoginManager, UserMixin, login_user,
    logout_user, login_required, current_user
)
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

app = Flask(__name__)

# ==========================================
# APPLICATION SECURITY CONFIGURATION
# ==========================================

secret_key = os.getenv("SECRET_KEY")

if not secret_key:
    raise RuntimeError("SECRET_KEY is missing from environment variables")

app.config["SECRET_KEY"] = secret_key
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("COOKIE_SECURE", "false").lower() == "true"
)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

csrf = CSRFProtect(app)


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_db_connection(autocommit=True):
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "expense_tracker"),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=autocommit
    )


# ==========================================
# USER MODEL
# ==========================================

class User(UserMixin):

    def __init__(self, user_id, name, email, password_hash):
        self.id = str(user_id)
        self.name = name
        self.email = email
        self.password_hash = password_hash


@login_manager.user_loader
def load_user(user_id):

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, email, password_hash
                FROM users
                WHERE id = %s
                """,
                (user_id,)
            )
            user = cursor.fetchone()

        if user:
            return User(
                user["id"],
                user["name"],
                user["email"],
                user["password_hash"]
            )

        return None

    except Exception:
        app.logger.exception("Failed to load user")
        return None

    finally:
        if connection:
            connection.close()


@login_manager.unauthorized_handler
def unauthorized():

    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentication required"}), 401

    return redirect(url_for("login"))


@app.errorhandler(CSRFError)
def handle_csrf_error(error):

    if request.path.startswith("/api/"):
        return jsonify({"error": "CSRF token missing or invalid"}), 400

    return "Invalid or missing CSRF token. Please try again.", 400


# ==========================================
# REGISTRATION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or len(name) > 100:
            flash("Please enter a valid name.")
            return render_template("register.html"), 400

        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 255:
            flash("Please enter a valid email address.")
            return render_template("register.html"), 400

        if len(password) < 8 or len(password) > 128:
            flash("Password must contain 8 to 128 characters.")
            return render_template("register.html"), 400

        password_hash = generate_password_hash(password)

        connection = None
        lock_acquired = False
        new_user = None

        try:
            connection = get_db_connection(autocommit=False)

            # Serialize registrations to safely identify the first user.
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT GET_LOCK('expense_tracker_registration', 10) AS lock_status"
                )
                lock_acquired = cursor.fetchone()["lock_status"] == 1

            if not lock_acquired:
                raise RuntimeError("Could not acquire registration lock")

            connection.begin()

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    INSERT INTO users (name, email, password_hash)
                    VALUES (%s, %s, %s)
                    """,
                    (name, email, password_hash)
                )

                user_id = cursor.lastrowid

                cursor.execute("SELECT COUNT(*) AS total FROM users")
                user_count = cursor.fetchone()["total"]

                # Assign existing legacy transactions to the first account only.
                if user_count == 1:
                    cursor.execute(
                        """
                        UPDATE transactions
                        SET user_id = %s
                        WHERE user_id IS NULL
                        """,
                        (user_id,)
                    )

                # Create default categories for this user.
                default_categories = [
                    (user_id, "Food", "expense"),
                    (user_id, "Travel", "expense"),
                    (user_id, "Shopping", "expense"),
                    (user_id, "Bills", "expense"),
                    (user_id, "Other", "expense"),
                    (user_id, "Salary", "income")
                ]

                cursor.executemany(
                    """
                    INSERT INTO categories (user_id, name, type)
                    VALUES (%s, %s, %s)
                    """,
                    default_categories
                )

                new_user = User(user_id, name, email, password_hash)

            connection.commit()

            login_user(new_user)
            flash("Registration successful. Welcome!")

            return redirect(url_for("home"))

        except pymysql.err.IntegrityError:
            if connection:
                connection.rollback()

            flash("This email address is already registered.")
            return render_template("register.html"), 409

        except Exception:
            if connection:
                connection.rollback()

            app.logger.exception("Registration failed")
            flash("Unable to complete registration. Please try again.")
            return render_template("register.html"), 500

        finally:
            if connection:
                if lock_acquired:
                    try:
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "SELECT RELEASE_LOCK('expense_tracker_registration')"
                            )
                    except Exception:
                        app.logger.exception("Could not release registration lock")

                connection.close()

    return render_template("register.html")


# ==========================================
# LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = None

        try:
            connection = get_db_connection()

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, name, email, password_hash
                    FROM users
                    WHERE email = %s
                    """,
                    (email,)
                )
                user_data = cursor.fetchone()

            if user_data and check_password_hash(
                user_data["password_hash"], password
            ):
                user = User(
                    user_data["id"],
                    user_data["name"],
                    user_data["email"],
                    user_data["password_hash"]
                )

                login_user(user)
                flash("Login successful.")

                next_page = request.args.get("next")

                # Avoid open redirects to external websites.
                if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                    return redirect(next_page)

                return redirect(url_for("home"))

            flash("Invalid email or password.")

        except Exception:
            app.logger.exception("Login failed")
            flash("Unable to login. Please try again.")

        finally:
            if connection:
                connection.close()

    return render_template("login.html")


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()
    flash("You have been logged out.")

    return redirect(url_for("login"))


# ==========================================
# HOME DASHBOARD
# ==========================================

@app.route("/")
@login_required
def home():
    return render_template("index.html", active_page="dashboard")


# ==========================================
# DATABASE CONNECTION TEST
# ==========================================

@app.route("/api/db-test", methods=["GET"])
@login_required
def db_test():

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS db_name")
            result = cursor.fetchone()

        return jsonify({
            "status": "success",
            "message": "MySQL connected successfully!",
            "database": result["db_name"]
        })

    except Exception:
        app.logger.exception("Database connection failed")

        return jsonify({
            "status": "error",
            "message": "Unable to connect to MySQL"
        }), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# ADD TRANSACTION
# ==========================================

@app.route("/api/transactions", methods=["POST"])
@login_required
def add_transaction():

    data = request.get_json(silent=True) or {}

    transaction_type = data.get("type")
    amount = data.get("amount")
    category = data.get("category")
    date = data.get("date")
    description = data.get("description", "")

    if transaction_type not in ["income", "expense"]:
        return jsonify({"error": "Invalid transaction type"}), 400

    try:
        amount = Decimal(str(amount))

        if not amount.is_finite() or amount <= 0 or amount >= Decimal("100000000"):
            return jsonify({"error": "Invalid transaction amount"}), 400

        amount = amount.quantize(Decimal("0.01"))

    except (InvalidOperation, ValueError, TypeError):
        return jsonify({"error": "Amount must be a valid number"}), 400

    if not isinstance(category, str) or not category.strip():
        return jsonify({"error": "Category is required"}), 400

    if len(category) > 100:
        return jsonify({"error": "Category is too long"}), 400

    try:
        datetime.strptime(date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    if not isinstance(description, str) or len(description) > 255:
        return jsonify({"error": "Invalid description"}), 400

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            # Always associate a transaction with the logged-in user.
            cursor.execute(
                """
                SELECT id
                FROM categories
                WHERE user_id = %s AND name = %s AND type = %s
                """,
                (current_user.id, category.strip(), transaction_type)
            )

            if not cursor.fetchone():
                return jsonify({"error": "Invalid category for this transaction"}), 400

            cursor.execute(
                """
                INSERT INTO transactions
                (user_id, type, amount, category, date, description)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    current_user.id,
                    transaction_type,
                    amount,
                    category.strip(),
                    date,
                    description.strip()
                )
            )

            transaction_id = cursor.lastrowid

        return jsonify({
            "status": "success",
            "message": "Transaction added successfully",
            "transaction_id": transaction_id
        }), 201

    except Exception:
        app.logger.exception("Failed to add transaction")
        return jsonify({"error": "Unable to save transaction"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# FETCH TRANSACTIONS
# ==========================================

@app.route("/api/transactions", methods=["GET"])
@login_required
def get_transactions():

    connection = None

    try:
        search = request.args.get("search", "").strip()
        transaction_type = request.args.get("type", "").strip()
        category = request.args.get("category", "").strip()
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()

        if len(search) > 255 or len(category) > 100:
            return jsonify({"error": "Invalid search or category length"}), 400

        if transaction_type not in ("", "income", "expense"):
            return jsonify({"error": "Invalid transaction type"}), 400

        for date_value in (date_from, date_to):
            if date_value:
                try:
                    datetime.strptime(date_value, "%Y-%m-%d")
                except ValueError:
                    return jsonify({"error": "Invalid date format"}), 400

        if date_from and date_to and date_from > date_to:
            return jsonify({"error": "From date cannot be after To date"}), 400

        query = """
            SELECT id, type, amount, category, date, description
            FROM transactions
            WHERE user_id = %s
        """
        params = [current_user.id]

        if search:
            query += " AND description LIKE %s"
            params.append(f"%{search}%")

        if transaction_type:
            query += " AND type = %s"
            params.append(transaction_type)

        if category:
            query += " AND category = %s"
            params.append(category)

        if date_from:
            query += " AND date >= %s"
            params.append(date_from)

        if date_to:
            query += " AND date <= %s"
            params.append(date_to)

        query += " ORDER BY date DESC, id DESC"

        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(query, tuple(params))
            transactions = cursor.fetchall()

            for transaction in transactions:
                transaction["amount"] = float(transaction["amount"])
                transaction["date"] = transaction["date"].isoformat()

        return jsonify(transactions)

    except Exception:
        app.logger.exception("Failed to fetch transactions")
        return jsonify({"error": "Unable to fetch transactions"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# FETCH CATEGORIES
# ==========================================

@app.route("/api/categories", methods=["GET"])
@login_required
def get_categories():

    connection = None

    try:
        transaction_type = request.args.get("type", "").strip()

        if transaction_type not in ("", "income", "expense"):
            return jsonify({"error": "Invalid category type"}), 400

        query = """
            SELECT id, name, type
            FROM categories
            WHERE user_id = %s
        """
        params = [current_user.id]

        if transaction_type:
            query += " AND type = %s"
            params.append(transaction_type)

        query += " ORDER BY name ASC"

        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(query, tuple(params))
            categories = cursor.fetchall()

        return jsonify(categories)

    except Exception:
        app.logger.exception("Failed to fetch categories")
        return jsonify({"error": "Unable to fetch categories"}), 500

    finally:
        if connection:
            connection.close()


# DELETE TRANSACTION
# ==========================================

@app.route("/api/transactions/<int:transaction_id>", methods=["DELETE"])
@login_required
def delete_transaction(transaction_id):

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM transactions
                WHERE id = %s AND user_id = %s
                """,
                (transaction_id, current_user.id)
            )

            if cursor.rowcount == 0:
                return jsonify({"error": "Transaction not found"}), 404

        return jsonify({
            "status": "success",
            "message": "Transaction deleted successfully"
        })

    except Exception:
        app.logger.exception("Failed to delete transaction")
        return jsonify({"error": "Unable to delete transaction"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# UPDATE TRANSACTION
# ==========================================

@app.route("/api/transactions/<int:transaction_id>", methods=["PUT"])
@login_required
def update_transaction(transaction_id):

    data = request.get_json(silent=True) or {}

    transaction_type = data.get("type")
    amount = data.get("amount")
    category = data.get("category")
    date = data.get("date")
    description = data.get("description", "")

    if transaction_type not in ("income", "expense"):
        return jsonify({"error": "Invalid transaction type"}), 400

    try:
        amount = Decimal(str(amount))

        if not amount.is_finite() or amount <= 0 or amount >= Decimal("100000000"):
            return jsonify({"error": "Invalid transaction amount"}), 400

        amount = amount.quantize(Decimal("0.01"))

    except (InvalidOperation, ValueError, TypeError):
        return jsonify({"error": "Amount must be a valid number"}), 400

    if not isinstance(category, str) or not category.strip() or len(category) > 100:
        return jsonify({"error": "Invalid category"}), 400

    try:
        datetime.strptime(date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    if not isinstance(description, str) or len(description) > 255:
        return jsonify({"error": "Invalid description"}), 400

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT id
                FROM categories
                WHERE user_id = %s AND name = %s AND type = %s
                """,
                (current_user.id, category.strip(), transaction_type)
            )

            if not cursor.fetchone():
                return jsonify({"error": "Invalid category for this transaction"}), 400

            cursor.execute(
                """
                UPDATE transactions
                SET type = %s,
                    amount = %s,
                    category = %s,
                    date = %s,
                    description = %s
                WHERE id = %s AND user_id = %s
                """,
                (
                    transaction_type,
                    amount,
                    category.strip(),
                    date,
                    description.strip(),
                    transaction_id,
                    current_user.id
                )
            )

            if cursor.rowcount == 0:
                cursor.execute(
                    "SELECT id FROM transactions WHERE id = %s AND user_id = %s",
                    (transaction_id, current_user.id)
                )

                if not cursor.fetchone():
                    return jsonify({"error": "Transaction not found"}), 404

        return jsonify({
            "status": "success",
            "message": "Transaction updated successfully"
        })

    except Exception:
        app.logger.exception("Failed to update transaction")
        return jsonify({"error": "Unable to update transaction"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# DASHBOARD SUMMARY
# ==========================================

@app.route("/api/summary", methods=["GET"])
@login_required
def get_summary():

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    COALESCE(
                        SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END),
                        0
                    ) AS total_income,

                    COALESCE(
                        SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END),
                        0
                    ) AS total_expenses

                FROM transactions
                WHERE user_id = %s
                """,
                (current_user.id,)
            )

            result = cursor.fetchone()

        income = float(result["total_income"])
        expenses = float(result["total_expenses"])

        return jsonify({
            "total_income": income,
            "total_expenses": expenses,
            "balance": income - expenses
        })

    except Exception:
        app.logger.exception("Failed to calculate dashboard summary")
        return jsonify({"error": "Unable to calculate dashboard summary"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# MONTHLY DASHBOARD SUMMARY
# ==========================================

@app.route("/api/monthly-summary", methods=["GET"])
@login_required
def get_monthly_summary():

    connection = None

    try:
        today = datetime.today()

        # Calculate the first day of the month, five months ago.
        month_index = (today.year * 12 + today.month - 1) - 5
        start_year = month_index // 12
        start_month = month_index % 12 + 1

        start_date = datetime(start_year, start_month, 1)

        # First day of the next month (exclusive end date).
        if today.month == 12:
            end_date = datetime(today.year + 1, 1, 1)
        else:
            end_date = datetime(today.year, today.month + 1, 1)

        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    DATE_FORMAT(date, '%%Y-%%m') AS month,
                    COALESCE(
                        SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END),
                        0
                    ) AS total_income,
                    COALESCE(
                        SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END),
                        0
                    ) AS total_expenses
                FROM transactions
                WHERE user_id = %s
                  AND date >= %s
                  AND date < %s
                GROUP BY DATE_FORMAT(date, '%%Y-%%m')
                ORDER BY month ASC
                """,
                (current_user.id, start_date, end_date)
            )

            rows = cursor.fetchall()

        # Convert database results into a month lookup.
        monthly_data = {
            row["month"]: {
                "income": float(row["total_income"]),
                "expenses": float(row["total_expenses"])
            }
            for row in rows
        }

        # Always return all six months, including months with no transactions.
        months = []

        for offset in range(6):
            month_index = (start_year * 12 + start_month - 1) + offset
            year = month_index // 12
            month_number = month_index % 12 + 1

            month_key = f"{year}-{month_number:02d}"

            month_values = monthly_data.get(
                month_key,
                {"income": 0.0, "expenses": 0.0}
            )

            months.append({
                "month": month_key,
                "income": month_values["income"],
                "expenses": month_values["expenses"]
            })

        return jsonify({"months": months})

    except Exception:
        app.logger.exception("Failed to calculate monthly summary")
        return jsonify({"error": "Unable to calculate monthly summary"}), 500

    finally:
        if connection:
            connection.close()



# ==========================================
# BUDGET MANAGEMENT
# ==========================================

@app.route("/api/budgets", methods=["GET"])
@login_required
def get_budgets():
    """
    Return monthly category budgets with actual spending.
    Query parameter: month=YYYY-MM (defaults to current month).
    """
    connection = None

    try:
        month = request.args.get(
            "month",
            datetime.today().strftime("%Y-%m")
        ).strip()

        try:
            month_start = datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            return jsonify({
                "error": "Invalid month format. Use YYYY-MM."
            }), 400

        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    b.id,
                    b.category_name,
                    b.amount AS budget_amount,
                    COALESCE(SUM(t.amount), 0) AS spent_amount
                FROM budgets AS b
                LEFT JOIN transactions AS t
                    ON t.user_id = b.user_id
                    AND t.category = b.category_name
                    AND t.type = 'expense'
                    AND t.date >= b.month_start
                    AND t.date < DATE_ADD(
                        b.month_start, INTERVAL 1 MONTH
                    )
                WHERE b.user_id = %s
                  AND b.month_start = %s
                GROUP BY
                    b.id,
                    b.category_name,
                    b.amount
                ORDER BY b.category_name ASC
                """,
                (current_user.id, month_start)
            )
            rows = cursor.fetchall()

        budgets = []
        total_budget = Decimal("0.00")
        total_spent = Decimal("0.00")

        for row in rows:
            budget_amount = Decimal(str(row["budget_amount"]))
            spent_amount = Decimal(str(row["spent_amount"] or 0))
            remaining = budget_amount - spent_amount

            progress = (
                float((spent_amount / budget_amount) * 100)
                if budget_amount > 0 else 0.0
            )

            total_budget += budget_amount
            total_spent += spent_amount

            budgets.append({
                "id": row["id"],
                "category": row["category_name"],
                "budget": float(budget_amount),
                "spent": float(spent_amount),
                "remaining": float(remaining),
                "progress": round(progress, 2),
                "overspent": spent_amount > budget_amount
            })

        total_remaining = total_budget - total_spent
        total_progress = (
            float((total_spent / total_budget) * 100)
            if total_budget > 0 else 0.0
        )

        return jsonify({
            "month": month,
            "summary": {
                "total_budget": float(total_budget),
                "total_spent": float(total_spent),
                "remaining": float(total_remaining),
                "progress": round(total_progress, 2),
                "overspent": total_spent > total_budget
            },
            "budgets": budgets
        }), 200

    except Exception:
        app.logger.exception("Failed to fetch budgets")
        return jsonify({"error": "Unable to fetch budgets"}), 500

    finally:
        if connection:
            connection.close()


@app.route("/api/budgets", methods=["POST"])
@login_required
def save_budget():
    """
    Create a monthly category budget or update the existing one.
    The database unique key (user_id, category_name, month_start)
    makes this an upsert for the logged-in user.
    """
    connection = None

    try:
        data = request.get_json(silent=True) or {}

        category = data.get("category")
        month = data.get("month")
        amount_value = data.get("amount")

        if not isinstance(category, str):
            return jsonify({"error": "Please select a valid category."}), 400

        category = category.strip()
        if not category or len(category) > 100:
            return jsonify({"error": "Please select a valid category."}), 400

        if not isinstance(month, str):
            return jsonify({"error": "Month is required in YYYY-MM format."}), 400

        month = month.strip()
        try:
            month_start = datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            return jsonify({
                "error": "Invalid month format. Use YYYY-MM."
            }), 400

        try:
            amount = Decimal(str(amount_value))
            if (
                not amount.is_finite()
                or amount <= 0
                or amount >= Decimal("100000000")
            ):
                raise InvalidOperation
            amount = amount.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError, TypeError):
            return jsonify({
                "error": "Budget amount must be a valid positive number."
            }), 400

        connection = get_db_connection()

        with connection.cursor() as cursor:
            # A budget can only be created for this user's expense category.
            cursor.execute(
                """
                SELECT id
                FROM categories
                WHERE user_id = %s
                  AND name = %s
                  AND type = 'expense'
                LIMIT 1
                """,
                (current_user.id, category)
            )

            if not cursor.fetchone():
                return jsonify({
                    "error": "Selected expense category was not found."
                }), 400

            # Insert a new budget or update the existing category/month budget.
            cursor.execute(
                """
                INSERT INTO budgets
                    (user_id, category_name, month_start, amount)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    amount = VALUES(amount)
                """,
                (
                    current_user.id,
                    category,
                    month_start,
                    amount
                )
            )

        return jsonify({
            "success": True,
            "message": "Budget saved successfully.",
            "budget": {
                "category": category,
                "month": month,
                "amount": float(amount)
            }
        }), 200

    except Exception:
        app.logger.exception("Failed to save budget")
        return jsonify({"error": "Unable to save budget"}), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# RUN APPLICATION
# ==========================================



# ==================== MULTI-PAGE NAVIGATION ====================

@app.route("/add-transaction")
@login_required
def add_transaction_page():
    return render_template("add_transaction.html", active_page="add-transaction")



@app.route("/transactions")
@login_required
def transactions_page():
    return render_template("transactions.html", active_page="transactions")


@app.route("/budgets")
@login_required
def budgets_page():
    return render_template("budgets.html", active_page="budgets")


@app.route("/reports")
@login_required
def reports_page():
    return render_template("index.html", active_page="reports")


@app.route("/categories")
@login_required
def categories_page():
    return render_template("index.html", active_page="categories")


@app.route("/settings")
@login_required
def settings_page():
    return render_template("index.html", active_page="settings")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

