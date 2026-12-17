
FROM python:3.12-slim

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY app.py .
COPY templates/ templates/
COPY static/ static/

# Flask application port
EXPOSE 5000

# Start Flask application
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:app"]
