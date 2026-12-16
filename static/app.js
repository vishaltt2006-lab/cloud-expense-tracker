
const form = document.getElementById("transaction-form");
const list = document.getElementById("transaction-list");

function formatMoney(amount) {
    return "₹" + Number(amount).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

// Fetch dashboard summary from MySQL
async function loadSummary() {
    const response = await fetch("/api/summary");

    if (!response.ok) {
        throw new Error("Unable to load dashboard summary");
    }

    const data = await response.json();

    document.getElementById("income").textContent =
        formatMoney(data.total_income);

    document.getElementById("expenses").textContent =
        formatMoney(data.total_expenses);

    document.getElementById("balance").textContent =
        formatMoney(data.balance);
}

// Fetch transactions from MySQL
async function loadTransactions() {
    const response = await fetch("/api/transactions");

    if (!response.ok) {
        throw new Error("Unable to load transactions");
    }

    const transactions = await response.json();

    renderTransactions(transactions);
}

// Display transactions
function renderTransactions(transactions) {
    list.replaceChildren();

    if (transactions.length === 0) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;
        cell.className = "empty";
        cell.textContent = "No transactions yet.";

        row.appendChild(cell);
        list.appendChild(row);
        return;
    }

    transactions.forEach(t => {
        const row = document.createElement("tr");

        const values = [
            t.description || "No description",
            t.category,
            t.date,
            t.type
        ];

        values.forEach(value => {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.appendChild(cell);
        });

        const amountCell = document.createElement("td");

        amountCell.textContent =
            (t.type === "income" ? "+" : "-") +
            formatMoney(t.amount);

        amountCell.className =
            t.type === "income" ? "positive" : "negative";

        row.appendChild(amountCell);

        const actionCell = document.createElement("td");
        const deleteButton = document.createElement("button");

        deleteButton.textContent = "Delete";
        deleteButton.className = "delete-btn";

        deleteButton.addEventListener("click", () => {
            deleteTransaction(t.id);
        });

        actionCell.appendChild(deleteButton);
        row.appendChild(actionCell);

        list.appendChild(row);
    });
}

// Add transaction to MySQL
form.addEventListener("submit", async function(event) {
    event.preventDefault();

    const transaction = {
        type: document.getElementById("type").value,
        amount: Number(document.getElementById("amount").value),
        category: document.getElementById("category").value,
        date: document.getElementById("date").value,
        description: document.getElementById("description").value.trim()
    };

    if (!Number.isFinite(transaction.amount) ||
        transaction.amount <= 0 ||
        !transaction.date) {
        alert("Enter a valid amount and date.");
        return;
    }

    try {
        const response = await fetch("/api/transactions", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(transaction)
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Transaction failed");
        }

        alert("Transaction saved to MySQL!");

        form.reset();

        document.getElementById("date").value =
            new Date().toLocaleDateString("en-CA");

        await refreshDashboard();

    } catch (error) {
        alert(error.message);
    }
});

// Delete transaction from MySQL
async function deleteTransaction(id) {
    if (!confirm("Are you sure you want to delete this transaction?")) {
        return;
    }

    try {
        const response = await fetch(`/api/transactions/${id}`, {
            method: "DELETE"
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Delete failed");
        }

        await refreshDashboard();

        alert("Transaction deleted successfully!");

    } catch (error) {
        alert(error.message);
    }
}

// Refresh dashboard
async function refreshDashboard() {
    await Promise.all([
        loadSummary(),
        loadTransactions()
    ]);
}

// Open transaction form
function showForm() {
    document.getElementById("add-transaction").scrollIntoView({
        behavior: "smooth"
    });
}

// Initial dashboard load
document.getElementById("date").value =
    new Date().toLocaleDateString("en-CA");

refreshDashboard().catch(error => {
    console.error(error);
    alert("Unable to load dashboard. Check Flask and MySQL.");
});

