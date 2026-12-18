

const form = document.getElementById("transaction-form");
const list = document.getElementById("transaction-list");

const csrfToken =
    document.querySelector('meta[name="csrf-token"]')?.content || "";

const categorySelect = document.getElementById("category");
const editPanel = document.getElementById("edit-transaction-panel");
const editForm = document.getElementById("edit-transaction-form");

let categories = [];
let searchTimer;

function formatMoney(amount) {
    return "₹" + Number(amount).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

async function apiRequest(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { ...(options.headers || {}) };

    if (["POST", "PUT", "DELETE"].includes(method)) {
        headers["X-CSRFToken"] = csrfToken;
    }

    if (options.body) {
        headers["Content-Type"] = "application/json";
    }

    const response = await fetch(url, {
        ...options,
        headers
    });

    const contentType = response.headers.get("content-type") || "";
    const result = contentType.includes("application/json")
        ? await response.json()
        : {};

    if (!response.ok) {
        throw new Error(result.error || `Request failed (${response.status})`);
    }

    return result;
}

async function loadSummary() {
    const data = await apiRequest("/api/summary");

    const income = document.getElementById("income");
    const expenses = document.getElementById("expenses");
    const balance = document.getElementById("balance");

    if (income) income.textContent = formatMoney(data.total_income);
    if (expenses) expenses.textContent = formatMoney(data.total_expenses);
    if (balance) balance.textContent = formatMoney(data.balance);
}

async function loadCategories() {
    categories = await apiRequest("/api/categories");

    populateCategorySelect(
        categorySelect,
        document.getElementById("type")?.value || ""
    );

    populateCategorySelect(
        document.getElementById("edit-category"),
        document.getElementById("edit-type")?.value || ""
    );

    const filter = document.getElementById("filter-category");

    if (filter) {
        const selected = filter.value;
        filter.replaceChildren(new Option("All Categories", ""));

        categories.forEach(category => {
            filter.appendChild(new Option(category.name, category.name));
        });

        filter.value = selected;
    }
}

function populateCategorySelect(select, type) {
    if (!select) return;

    const selected = select.value;
    select.replaceChildren(new Option("Select Category", ""));

    categories
        .filter(category => !type || category.type === type)
        .forEach(category => {
            select.appendChild(new Option(category.name, category.name));
        });

    if ([...select.options].some(option => option.value === selected)) {
        select.value = selected;
    }
}

async function loadTransactions() {
    if (!list) return;

    const params = new URLSearchParams();

    const search = document.getElementById("transaction-search")?.value.trim() || "";
    const type = document.getElementById("filter-type")?.value || "";
    const category = document.getElementById("filter-category")?.value || "";
    const dateFrom = document.getElementById("filter-date-from")?.value || "";
    const dateTo = document.getElementById("filter-date-to")?.value || "";

    if (search) params.set("search", search);
    if (type) params.set("type", type);
    if (category) params.set("category", category);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);

    const query = params.toString();
    const transactions = await apiRequest(
        "/api/transactions" + (query ? `?${query}` : "")
    );

    renderTransactions(transactions);
}

function renderTransactions(transactions) {
    if (!list) return;
    list.replaceChildren();

    if (!transactions.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;
        cell.className = "empty";
        cell.textContent = "No transactions found.";

        row.appendChild(cell);
        list.appendChild(row);
        return;
    }

    transactions.forEach(transaction => {
        const row = document.createElement("tr");

        const values = [
            transaction.description || "No description",
            transaction.category,
            transaction.date,
            transaction.type
        ];

        values.forEach(value => {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.appendChild(cell);
        });

        const amountCell = document.createElement("td");
        amountCell.textContent =
            (transaction.type === "income" ? "+" : "-") +
            formatMoney(transaction.amount);

        amountCell.className =
            transaction.type === "income" ? "positive" : "negative";

        row.appendChild(amountCell);

        const actionCell = document.createElement("td");

        const editButton = document.createElement("button");
        editButton.textContent = "Edit";
        editButton.className = "edit-btn";
        editButton.addEventListener("click", () => {
            openEditForm(transaction);
        });

        const deleteButton = document.createElement("button");
        deleteButton.textContent = "Delete";
        deleteButton.className = "delete-btn";
        deleteButton.addEventListener("click", () => {
            deleteTransaction(transaction.id);
        });

        actionCell.append(editButton, deleteButton);
        row.appendChild(actionCell);
        list.appendChild(row);
    });
}


async function loadMonthlyChart() {
    const chart = document.getElementById("monthly-chart");
    if (!chart) return;

    try {
        const data = await apiRequest("/api/monthly-summary");
        chart.replaceChildren();

        if (!data.months || !data.months.length) {
            const message = document.createElement("p");
            message.className = "chart-message";
            message.textContent = "No monthly data available.";
            chart.appendChild(message);
            return;
        }

        const maxValue = Math.max(
            1,
            ...data.months.flatMap(month => [
                Number(month.income),
                Number(month.expenses)
            ])
        );

        data.months.forEach(month => {
            const monthBox = document.createElement("div");
            monthBox.className = "chart-month";

            const bars = document.createElement("div");
            bars.className = "chart-bars";

            const incomeBar = document.createElement("div");
            incomeBar.className = "chart-bar income-bar";

            const expenseBar = document.createElement("div");
            expenseBar.className = "chart-bar expense-bar";

            const income = Number(month.income) || 0;
            const expenses = Number(month.expenses) || 0;

            incomeBar.style.height =
                `${Math.max(3, (income / maxValue) * 140)}px`;

            expenseBar.style.height =
                `${Math.max(3, (expenses / maxValue) * 140)}px`;

            incomeBar.title = `Income: ${formatMoney(income)}`;
            expenseBar.title = `Expenses: ${formatMoney(expenses)}`;

            bars.append(incomeBar, expenseBar);

            const label = document.createElement("span");
            label.className = "chart-month-label";

            const date = new Date(`${month.month}-01T00:00:00`);
            label.textContent = date.toLocaleDateString("en-IN", {
                month: "short"
            });

            monthBox.append(bars, label);
            chart.appendChild(monthBox);
        });

    } catch (error) {
        console.error("Monthly chart error:", error);

        chart.replaceChildren();

        const message = document.createElement("p");
        message.className = "chart-message";
        message.textContent = "Unable to load monthly data.";
        chart.appendChild(message);
    }
}

form?.addEventListener("submit", async event => {
    event.preventDefault();

    const transaction = {
        type: document.getElementById("type").value,
        amount: Number(document.getElementById("amount").value),
        category: categorySelect.value,
        date: document.getElementById("date").value,
        description: document.getElementById("description").value.trim()
    };

    if (
        !Number.isFinite(transaction.amount) ||
        transaction.amount <= 0 ||
        !transaction.category ||
        !transaction.date
    ) {
        alert("Please enter valid transaction details.");
        return;
    }

    try {
        await apiRequest("/api/transactions", {
            method: "POST",
            body: JSON.stringify(transaction)
        });

        alert("Transaction saved successfully!");
        form.reset();
        if (document.getElementById("date")) document.getElementById("date").value =
            new Date().toLocaleDateString("en-CA");

        await loadCategories();
        await refreshDashboard();
    } catch (error) {
        alert(error.message);
    }
});

function openEditForm(transaction) {
    document.getElementById("edit-transaction-id").value = transaction.id;
    document.getElementById("edit-type").value = transaction.type;

    populateCategorySelect(
        document.getElementById("edit-category"),
        transaction.type
    );

    document.getElementById("edit-amount").value = transaction.amount;
    document.getElementById("edit-category").value = transaction.category;
    document.getElementById("edit-date").value = transaction.date;
    document.getElementById("edit-description").value =
        transaction.description || "";

    editPanel.hidden = false;
    editPanel.scrollIntoView({ behavior: "smooth", block: "center" });
}

editForm?.addEventListener("submit", async event => {
    event.preventDefault();

    const id = document.getElementById("edit-transaction-id").value;

    const transaction = {
        type: document.getElementById("edit-type").value,
        amount: Number(document.getElementById("edit-amount").value),
        category: document.getElementById("edit-category").value,
        date: document.getElementById("edit-date").value,
        description: document.getElementById("edit-description").value.trim()
    };

    if (
        !Number.isFinite(transaction.amount) ||
        transaction.amount <= 0 ||
        !transaction.category ||
        !transaction.date
    ) {
        alert("Please enter valid transaction details.");
        return;
    }

    try {
        await apiRequest(`/api/transactions/${id}`, {
            method: "PUT",
            body: JSON.stringify(transaction)
        });

        alert("Transaction updated successfully!");
        editPanel.hidden = true;

        await loadCategories();
        await refreshDashboard();
    } catch (error) {
        alert(error.message);
    }
});

async function deleteTransaction(id) {
    if (!confirm("Are you sure you want to delete this transaction?")) {
        return;
    }

    try {
        await apiRequest(`/api/transactions/${id}`, {
            method: "DELETE"
        });

        alert("Transaction deleted successfully!");
        await refreshDashboard();
    } catch (error) {
        alert(error.message);
    }
}

async function refreshDashboard() {
    const tasks = [];

    if (
        document.getElementById("income") ||
        document.getElementById("expenses") ||
        document.getElementById("balance")
    ) {
        tasks.push(loadSummary());
    }

    if (list) {
        tasks.push(loadTransactions());
    }

    if (document.getElementById("monthly-chart")) {
        tasks.push(loadMonthlyChart());
    }

    await Promise.all(tasks);
}

document.getElementById("type")?.addEventListener("change", event => {
    populateCategorySelect(categorySelect, event.target.value);
});

document.getElementById("edit-type")?.addEventListener("change", event => {
    populateCategorySelect(
        document.getElementById("edit-category"),
        event.target.value
    );
});

document.getElementById("transaction-search")?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
        loadTransactions().catch(error => alert(error.message));
    }, 350);
});

[
    "filter-type",
    "filter-category",
    "filter-date-from",
    "filter-date-to"
].forEach(id => {
    document.getElementById(id)?.addEventListener("change", () => {
        loadTransactions().catch(error => alert(error.message));
    });
});

document.getElementById("clear-filters")?.addEventListener("click", () => {
    document.getElementById("transaction-search").value = "";
    document.getElementById("filter-type").value = "";
    document.getElementById("filter-category").value = "";
    document.getElementById("filter-date-from").value = "";
    document.getElementById("filter-date-to").value = "";

    loadTransactions().catch(error => alert(error.message));
});

document.getElementById("cancel-edit")?.addEventListener("click", () => {
    editPanel.hidden = true;
    editForm.reset();
});

function showForm() {
    document.getElementById("add-transaction").scrollIntoView({
        behavior: "smooth"
    });
}

if (document.getElementById("date")) document.getElementById("date").value =
    new Date().toLocaleDateString("en-CA");

async function initializeDashboard() {
    try {
        await loadCategories();
        await refreshDashboard();
    } catch (error) {
        console.error(error);
        alert("Unable to load dashboard. Check Flask and MySQL.");
    }
}

initializeDashboard();



/* ==========================================
   EXPENSEFLOW - BUDGET MANAGEMENT
========================================== */

(function () {
    "use strict";

    const budgetForm = document.getElementById("budget-form");
    if (!budgetForm) return;

    const monthInput = document.getElementById("budget-month");
    const categoryInput = document.getElementById("budget-category");
    const amountInput = document.getElementById("budget-amount");
    const budgetList = document.getElementById("budget-list");
    const budgetMessage = document.getElementById("budget-message");

    const totalElement = document.getElementById("budget-total");
    const spentElement = document.getElementById("budget-spent");
    const remainingElement = document.getElementById("budget-remaining");

    const csrfToken =
        document.querySelector('meta[name="csrf-token"]')?.content || "";

    const money = value =>
        new Intl.NumberFormat("en-IN", {
            style: "currency",
            currency: "INR"
        }).format(Number(value || 0));

    const currentMonth = () => {
        const now = new Date();
        return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    };

    monthInput.value = currentMonth();

    async function budgetRequest(url, options = {}) {
        const response = await fetch(url, {
            ...options,
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken,
                ...options.headers
            }
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || data.message || "Request failed");
        }

        return data;
    }

    async function loadBudgetCategories() {
        try {
            const data = await budgetRequest("/api/categories");

            const categories = Array.isArray(data)
                ? data
                : (data.categories || []);

            categoryInput.innerHTML =
                '<option value="">Select Category</option>';

            categories.forEach(item => {
                const category = typeof item === "string"
                    ? item
                    : (item.name || item.category || item.category_name);

                if (!category) return;

                const option = document.createElement("option");
                option.value = category;
                option.textContent = category;
                categoryInput.appendChild(option);
            });

        } catch (error) {
            console.error("Budget categories:", error);
        }
    }

    async function loadBudgets() {
        const month = monthInput.value;

        if (!month) return;

        try {
            const data = await budgetRequest(
                `/api/budgets?month=${encodeURIComponent(month)}`
            );

            const budgets = data.budgets || [];
            const summary = data.summary || {};

            totalElement.textContent = money(
                summary.total_budget ??
                budgets.reduce((sum, item) => sum + Number(item.amount || 0), 0)
            );

            spentElement.textContent = money(
                summary.total_spent ??
                budgets.reduce((sum, item) => sum + Number(item.spent || 0), 0)
            );

            remainingElement.textContent = money(
                summary.remaining ??
                budgets.reduce((sum, item) => sum + Number(item.remaining || 0), 0)
            );

            renderBudgets(budgets);

        } catch (error) {
            budgetList.textContent = error.message;
            console.error("Budget loading:", error);
        }
    }

    function renderBudgets(budgets) {
        budgetList.innerHTML = "";

        if (!budgets.length) {
            budgetList.textContent =
                "No budgets for this month. Create your first budget.";
            return;
        }

        budgets.forEach(item => {
            const amount = Number(item.amount || 0);
            const spent = Number(item.spent || 0);
            const remaining = Number(item.remaining ?? amount - spent);

            const progress = Math.min(
                100,
                amount > 0 ? (spent / amount) * 100 : 0
            );

            const overspent = item.overspent || spent > amount;

            const card = document.createElement("div");
            card.className = "budget-item";

            const heading = document.createElement("div");
            heading.className = "budget-item-heading";

            const name = document.createElement("strong");
            name.textContent = item.category_name || item.category || "Category";

            const status = document.createElement("span");
            status.textContent = overspent
                ? "Overspending"
                : `${progress.toFixed(1)}% used`;

            heading.append(name, status);

            const details = document.createElement("p");
            details.textContent =
                `Spent: ${money(spent)} / Budget: ${money(amount)}`;

            const bar = document.createElement("div");
            bar.className = "budget-progress";

            const fill = document.createElement("div");
            fill.className = "budget-progress-fill";
            fill.style.width = `${progress}%`;

            if (overspent) {
                fill.classList.add("overspent");
            }

            bar.appendChild(fill);

            const remainingText = document.createElement("p");
            remainingText.textContent = overspent
                ? `Over budget by ${money(Math.abs(remaining))}`
                : `Remaining: ${money(remaining)}`;

            if (overspent) {
                remainingText.classList.add("budget-warning");
            }

            card.append(heading, details, bar, remainingText);
            budgetList.appendChild(card);
        });
    }

    budgetForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const category = categoryInput.value;
        const month = monthInput.value;
        const amount = Number(amountInput.value);

        if (!category || !month || !Number.isFinite(amount) || amount <= 0) {
            budgetMessage.textContent = "Please enter valid budget details.";
            return;
        }

        try {
            budgetMessage.textContent = "Saving budget...";

            await budgetRequest("/api/budgets", {
                method: "POST",
                body: JSON.stringify({
                    category,
                    month,
                    amount
                })
            });

            budgetMessage.textContent = "Budget saved successfully!";
            amountInput.value = "";

            await loadBudgets();

        } catch (error) {
            budgetMessage.textContent = error.message;
        }
    });

    monthInput.addEventListener("change", loadBudgets);

    loadBudgetCategories();
    loadBudgets();

})();

