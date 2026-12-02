FROM python:3.12-slim
WORKDIR /app
COPY bot.py webhook.py /app/
RUN mkdir /app/data && chown -R 10001:10001 /app
USER 10001:10001
ENV DB_PATH=/app/data/bot.sqlite3 PYTHONUNBUFFERED=1
CMD ["python","webhook.py"]
