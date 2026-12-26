FROM python:3.13-slim
WORKDIR /app
COPY requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt
COPY disputelens/ disputelens/
COPY fixtures/ fixtures/
USER 10001:10001
CMD ["python", "-m", "uvicorn", "disputelens.api:app", "--host", "0.0.0.0", "--port", "4242", "--no-access-log"]
