FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir pika==1.4.4 PyMySQL==1.2.3

COPY notificador.py ./

CMD ["python", "notificador.py"]
