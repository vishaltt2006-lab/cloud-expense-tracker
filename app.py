
from flask import Flask, render_template, request, jsonify
import pymysql
import os
from dotenv import load_dotenv
from decimal import Decimal, InvalidOperation
from datetime import datetime

# Load environment variables from .env
load_dotenv()

# Initialize Flask application
app = Flask(__name__)


# ==========================================
# STEP 8: MYSQL DATABASE CONNECTION
# ==========================================

def get_db_connection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "expense_tracker"),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True
    )


# Home route
@app.route("/")
def home():
    return render_template("index.html")


# Test database connection
@app.route("/api/db-test", methods=["GET"])
def db_test():

    try:
        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT DATABASE() AS db_name")
                result = cursor.fetchone()

            return jsonify({
                "status": "success",
                "message": "MySQL connected successfully!",
                "database": result["db_name"]
            })

        finally:
            connection.close()

    except Exception:
        app.logger.exception("Database connection failed")

        return jsonify({
            "status": "error",
            "message": "Unable to connect to MySQL"
        }), 500


# ==========================================
# STEP 9: ADD TRANSACTION API (POST)
# ==========================================

@app.route("/api/transactions", methods=["POST"])
def add_transaction():

    data = request.get_json(silent=True) or {}

    transaction_type = data.get("type")
    amount = data.get("amount")
    category = data.get("category")
    date = data.get("date")
    description = data.get("description", "")

    # Validate transaction type
    if transaction_type not in ["income", "expense"]:
        return jsonify({
            "error": "Invalid transaction type"
        }), 400

    # Validate amount
    try:
        amount = Decimal(str(amount))

        if not amount.is_finite() or amount <= 0 or amount >= Decimal("100000000"):
            return jsonify({
                "error": "Invalid transaction amount"
            }), 400

        amount = amount.quantize(Decimal("0.01"))

    except (InvalidOperation, ValueError, TypeError):
        return jsonify({
            "error": "Amount must be a valid number"
        }), 400

    # Validate category
    if not isinstance(category, str) or not category.strip():
        return jsonify({
            "error": "Category is required"
        }), 400

    if len(category) > 100:
        return jsonify({
            "error": "Category is too long"
        }), 400

    # Validate date
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return jsonify({
            "error": "Invalid date format. Use YYYY-MM-DD"
        }), 400

    # Validate description
    if not isinstance(description, str) or len(description) > 255:
        return jsonify({
            "error": "Invalid description"
        }), 400

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            sql = """
                INSERT INTO transactions
                (type, amount, category, date, description)
                VALUES (%s, %s, %s, %s, %s)
            """

            cursor.execute(sql, (
                transaction_type,
                amount,
                category.strip(),
                date,
                description.strip()
            ))

            transaction_id = cursor.lastrowid

        return jsonify({
            "status": "success",
            "message": "Transaction added successfully",
            "transaction_id": transaction_id
        }), 201

    except Exception:
        app.logger.exception("Failed to add transaction")

        return jsonify({
            "error": "Unable to save transaction"
        }), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# STEP 10: FETCH TRANSACTIONS API (GET)
# ==========================================

@app.route("/api/transactions", methods=["GET"])
def get_transactions():

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            sql = """
                SELECT
                    id,
                    type,
                    amount,
                    category,
                    date,
                    description
                FROM transactions
                ORDER BY date DESC, id DESC
            """

            cursor.execute(sql)
            transactions = cursor.fetchall()

            for transaction in transactions:
                transaction["amount"] = float(transaction["amount"])
                transaction["date"] = transaction["date"].isoformat()

        return jsonify(transactions)

    except Exception:
        app.logger.exception("Failed to fetch transactions")

        return jsonify({
            "error": "Unable to fetch transactions"
        }), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# STEP 11: DELETE TRANSACTION API (DELETE)
# ==========================================

@app.route("/api/transactions/<int:transaction_id>",
           methods=["DELETE"])
def delete_transaction(transaction_id):

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            sql = """
                DELETE FROM transactions
                WHERE id = %s
            """

            cursor.execute(sql, (transaction_id,))

            if cursor.rowcount == 0:
                return jsonify({
                    "error": "Transaction not found"
                }), 404

        return jsonify({
            "status": "success",
            "message": "Transaction deleted successfully"
        })

    except Exception:
        app.logger.exception("Failed to delete transaction")

        return jsonify({
            "error": "Unable to delete transaction"
        }), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# STEP 12: DASHBOARD SUMMARY API (GET)
# ==========================================

@app.route("/api/summary", methods=["GET"])
def get_summary():

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:

            sql = """
                SELECT

                    COALESCE(
                        SUM(
                            CASE
                                WHEN type = 'income'
                                THEN amount
                                ELSE 0
                            END
                        ), 0
                    ) AS total_income,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN type = 'expense'
                                THEN amount
                                ELSE 0
                            END
                        ), 0
                    ) AS total_expenses

                FROM transactions
            """

            cursor.execute(sql)
            result = cursor.fetchone()

        income = float(result["total_income"])
        expenses = float(result["total_expenses"])

        balance = income - expenses

        return jsonify({
            "total_income": income,
            "total_expenses": expenses,
            "balance": balance
        })

    except Exception:
        app.logger.exception("Failed to calculate dashboard summary")

        return jsonify({
            "error": "Unable to calculate dashboard summary"
        }), 500

    finally:
        if connection:
            connection.close()


# ==========================================
# RUN FLASK APPLICATION
# ==========================================

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

