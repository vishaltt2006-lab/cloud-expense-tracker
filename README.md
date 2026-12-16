# cloud-expense-tracker
A cloud-based expense tracker application built using Python Flask, MySQL and DevOps tools.

# Cloud Expense Tracker

A web-based application to manage daily income and expenses using Python Flask and MySQL.

## Features

- Add income and expense transactions
- Delete transactions
- View transaction history
- Calculate total income
- Calculate total expenses
- Display available balance
- Dynamic dashboard
- MySQL database integration
- REST API integration

## Technology Stack

| Technology | Purpose |
|---|---|
| HTML | Frontend structure |
| CSS | UI styling |
| JavaScript | Dynamic functionality |
| Python Flask | Backend |
| MySQL | Database |
| Git | Version control |
| GitHub | Source code management |

## Application Architecture

User
  |
  v
Frontend (HTML, CSS, JavaScript)
  |
  v
Flask REST API
  |
  v
MySQL Database

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/summary | Dashboard summary |
| GET | /api/transactions | Fetch transactions |
| POST | /api/transactions | Add transaction |
| DELETE | /api/transactions/:id | Delete transaction |

## Project Setup

1. Clone the repository.
2. Create a Python virtual environment.
3. Install dependencies using requirements.txt.
4. Configure MySQL database credentials.
5. Run the Flask application.

## Future Enhancements

- Docker containerization
- Docker Compose
- AWS EC2 deployment
- Amazon RDS MySQL
- Jenkins CI/CD
- CloudWatch monitoring
- Terraform

