FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir "websockets>=12,<17"

COPY consumer/ais_consumer.py consumer/sources.py /app/consumer/

CMD ["python", "-u", "consumer/ais_consumer.py"]
