FROM python:3.12-slim
WORKDIR /app
COPY bot.py webhook.py entrypoint.py core.py backup.py topics.py crm.py sales.py first_touch.py commerce.py stable.py prospects.py workspace.py scenario_store.py scenario_spike.py scenario_intent.py scenario_analytics.py crm.html crm.js /app/
COPY scenarios/kizinka_v1.json /app/scenarios/kizinka_v1.json
RUN mkdir -m 700 /app/data && chown 10001:10001 /app/data
USER 0:0
ENV DB_PATH=/app/data/bot.sqlite3 PYTHONUNBUFFERED=1
ENTRYPOINT ["python","/app/entrypoint.py"]
CMD ["python","webhook.py"]
