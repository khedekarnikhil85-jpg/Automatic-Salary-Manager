
from flask import Flask, render_template, jsonify, request
from flask_socketio import SocketIO
from flask_cors import CORS
from threading import Lock
import time

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key"

CORS(app)
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading"
)

data_lock = Lock()

# Initial Demo Data
user_data = {
    "salary": 50000.0,

    "expenses": [
        {
            "id": 1,
            "title": "Room Rent",
            "amount": 15000.0,
            "category": "Rent"
        },
        {
            "id": 2,
            "title": "Groceries",
            "amount": 5000.0,
            "category": "Food"
        }
    ],

    "budget_rules": {
        "Rent": 30,
        "Food": 20,
        "Transport": 10,
        "Bills": 10,
        "Entertainment": 10,
        "Savings": 20
    }
}

EXPENSE_CATEGORIES = {
    "Rent", "Food", "Transport",
    "Bills", "Entertainment"
}


def dashboard_payload():

    with data_lock:
        salary = float(user_data["salary"])
        expenses = [
            dict(item) for item in user_data["expenses"]
        ]
        rules = dict(user_data["budget_rules"])

    budget_split = {
        category: round(
            salary * (float(percent) / 100), 2
        )
        for category, percent in rules.items()
    }

    total_expenses = round(
        sum(item["amount"] for item in expenses), 2
    )

    return {
        "salary": salary,
        "expenses": expenses,
        "budget_rules": rules,
        "budget_split": budget_split,
        "total_expenses": total_expenses,
        "remaining_balance": round(
            salary - total_expenses, 2
        )
    }


# HOME PAGE
@app.route("/")
def index():
    return render_template("index.html")


# DASHBOARD API
@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    return jsonify(dashboard_payload())


# UPDATE SALARY AND BUDGET SETTINGS
@app.route("/api/settings", methods=["POST"])
def update_settings():

    data = request.get_json(silent=True) or {}

    try:
        salary = float(
            data.get("salary", user_data["salary"])
        )

        if salary <= 0:
            return jsonify({
                "error": "Salary must be greater than zero."
            }), 400

        incoming_rules = data.get("budget_rules", {})

        if not isinstance(incoming_rules, dict):
            return jsonify({
                "error": "Budget rules must be an object."
            }), 400

        with data_lock:

            updated_rules = dict(
                user_data["budget_rules"]
            )

            for category in updated_rules:

                if category in incoming_rules:

                    value = float(
                        incoming_rules[category]
                    )

                    if value < 0 or value > 100:
                        return jsonify({
                            "error": f"{category} must be between 0 and 100."
                        }), 400

                    updated_rules[category] = value

            total_percent = sum(updated_rules.values())

            if abs(total_percent - 100) > 0.01:
                return jsonify({
                    "error": (
                        f"Budget percentages must total 100%. "
                        f"Current total: {total_percent:g}%."
                    )
                }), 400

            user_data["salary"] = salary
            user_data["budget_rules"] = updated_rules

        return jsonify({
            "message": "Settings updated successfully."
        })

    except (TypeError, ValueError):
        return jsonify({
            "error": "Please enter valid numeric values."
        }), 400


# ADD EXPENSE
@app.route("/api/expenses", methods=["POST"])
def add_expense():

    data = request.get_json(silent=True) or {}

    title = str(data.get("title", "")).strip()
    category = str(
        data.get("category", "Entertainment")
    ).strip()

    try:
        amount = float(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({
            "error": "Enter a valid expense amount."
        }), 400

    if not title:
        return jsonify({
            "error": "Please enter an expense name."
        }), 400

    if amount <= 0:
        return jsonify({
            "error": "Expense amount must be greater than zero."
        }), 400

    if category not in EXPENSE_CATEGORIES:
        return jsonify({
            "error": "Please select a valid category."
        }), 400

    with data_lock:

        new_id = int(time.time() * 1000)

        existing_ids = {
            item["id"] for item in user_data["expenses"]
        }

        while new_id in existing_ids:
            new_id += 1

        expense = {
            "id": new_id,
            "title": title[:80],
            "amount": round(amount, 2),
            "category": category
        }

        user_data["expenses"].append(expense)

    payload = dashboard_payload()

    socketio.emit("dashboard_updated", payload)

    if (
        payload["salary"] > 0
        and payload["total_expenses"] / payload["salary"] >= 0.75
    ):
        socketio.emit("alert", {
            "type": "danger",
            "message": (
                "Warning: You have used 75% or more "
                "of your monthly salary."
            )
        })

    return jsonify({
        "message": "Expense added successfully.",
        "dashboard": payload
    }), 201


# DELETE EXPENSE
@app.route(
    "/api/expenses/delete/<int:exp_id>",
    methods=["DELETE"]
)
def delete_expense(exp_id):

    with data_lock:

        old_count = len(user_data["expenses"])

        user_data["expenses"] = [
            item
            for item in user_data["expenses"]
            if item["id"] != exp_id
        ]

        deleted = (
            len(user_data["expenses"]) < old_count
        )

    if not deleted:
        return jsonify({
            "error": "Expense not found."
        }), 404

    payload = dashboard_payload()

    socketio.emit("dashboard_updated", payload)

    return jsonify({
        "message": "Expense deleted successfully.",
        "dashboard": payload
    })


# AI FINANCIAL COACH
@app.route("/api/ai/coach", methods=["POST"])
def ai_coach():

    data = request.get_json(silent=True) or {}

    question = str(
        data.get("message", "")
    ).strip().lower()

    if not question:
        return jsonify({
            "error": "Please type a question first."
        }), 400

    dashboard = dashboard_payload()

    salary = dashboard["salary"]
    total_exp = dashboard["total_expenses"]
    remaining = dashboard["remaining_balance"]

    rules = dashboard["budget_rules"]

    savings_percent = rules["Savings"]

    savings_amount = (
        salary * savings_percent / 100
    )

    rent_budget = (
        salary * rules["Rent"] / 100
    )

    expense_percent = (
        total_exp / salary * 100
        if salary else 0
    )

    # 1. STATUS AND REPORT
    if any(word in question for word in [
        "status", "report", "balance",
        "बैलेंस", "खर्च किया", "हिसाब",
        "ट्रैक", "स्थिति", "समरी", "रिपोर्ट"
    ]):

        reply = (
            f"📊 Live Status Report: "
            f"आपकी कुल सैलरी ₹{salary:,.2f} है। "
            f"अब तक ₹{total_exp:,.2f} खर्च हुए हैं "
            f"और ₹{remaining:,.2f} बैलेंस बचा है।"
        )

    # 2. SAVINGS
    elif any(word in question for word in [
        "बचत", "save", "saving",
        "सेविंग्स", "बचाने", "बचाऊं", "बचाया"
    ]):

        reply = (
            f"💰 Savings Advice: आपके बजट के अनुसार "
            f"हर महीने ₹{savings_amount:,.2f} "
            f"({savings_percent:g}%) बचत का लक्ष्य है। "
            "पहले जरूरी खर्चों का हिसाब रखें।"
        )

    # 3. EXPENSE CONTROL
    elif any(word in question for word in [
        "over", "overspend", "फालतू",
        "कंट्रोल", "शॉपिंग", "उड़ा", "खर्च कम"
    ]):

        if expense_percent >= 75:

            reply = (
                f"⚠️ Spending Alert: आपने सैलरी का "
                f"{expense_percent:.1f}% खर्च कर दिया है। "
                "अगले खर्चों से पहले जरूरी और "
                "गैर-जरूरी खर्च अलग करें।"
            )

        else:

            reply = (
                f"✅ Spending Check: अभी खर्च "
                f"सैलरी का {expense_percent:.1f}% है। "
                "खरीदारी से पहले अपना बजट जांचें।"
            )

    # 4. EMERGENCY FUND
    elif any(word in question for word in [
        "emergency", "इमरजेंसी",
        "आपातकाल", "सुरक्षा"
    ]):

        monthly_expense = max(
            salary - savings_amount, 0
        )

        ideal_fund = monthly_expense * 6

        reply = (
            "🏦 Emergency Fund: एक सामान्य "
            "planning target लगभग 6 महीने के "
            "जरूरी खर्चों के बराबर हो सकता है। "
            f"आपके बजट के आधार पर यह ₹{ideal_fund:,.2f} है।"
        )

    # 5. GOAL PLANNING
    elif any(word in question for word in [
        "bike", "car", "laptop",
        "emi", "ईएमआई", "loan", "लोन", "खरीद"
    ]):

        reply = (
            f"🎯 Goal Planning: आपका मौजूदा "
            f"monthly savings allocation ₹{savings_amount:,.2f} है। "
            "खरीदारी से पहले कुल कीमत, ब्याज, "
            "EMI और जरूरी खर्चों को जांचें।"
        )

    # 6. BUDGET RULES
    elif any(word in question for word in [
        "नियम", "rule", "50/", "split",
        "स्प्लिट", "प्रतिशत", "budget"
    ]):

        reply = (
            "🧬 Budget Rules: आपका current custom split है: "
            f"Rent {rules['Rent']:g}%, "
            f"Food {rules['Food']:g}%, "
            f"Transport {rules['Transport']:g}%, "
            f"Bills {rules['Bills']:g}%, "
            f"Entertainment {rules['Entertainment']:g}%, "
            f"Savings {rules['Savings']:g}%. "
            "सभी percentages का total 100% होना चाहिए।"
        )

    # 7. RENT AND FOOD
    elif any(word in question for word in [
        "किराया", "rent", "रूम",
        "खाना", "food", "पेट्रोल", "बिल", "bill"
    ]):

        reply = (
            f"🏠 Fixed Costs: आपके बजट के अनुसार "
            f"Rent allocation ₹{rent_budget:,.2f} है। "
            "अपने वास्तविक rent, food और bills को "
            "Expense Tracker में दर्ज करें।"
        )

    # 8. INVESTMENT
    elif any(word in question for word in [
        "invest", "इन्वेस्ट", "क्रेडिट",
        "credit", "mutual", "sip",
        "सिबिल", "बीमा", "insurance", "निवेश"
    ]):

        reply = (
            "📘 Financial Learning: निवेश से पहले "
            "emergency savings, जोखिम और समय-सीमा समझें। "
            "कोई भी निवेश guaranteed return नहीं देता।"
        )

    # DEFAULT RESPONSE
    else:

        reply = (
            f"🤖 Salary Manager: आपने अपनी सैलरी का "
            f"{expense_percent:.1f}% खर्च किया है। "
            "आप मुझसे budget status, savings, "
            "emergency fund, rent या खर्च कम करने "
            "के तरीकों के बारे में पूछ सकते हैं।"
        )

    return jsonify({
        "reply": reply
    })


# RUN SERVER
if __name__ == "__main__":

    socketio.run(
        app,
        debug=False,
        use_reloader=False,
        port=5000
    )
