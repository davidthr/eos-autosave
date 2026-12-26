FROM python:3.13-slim
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
COPY backup.py server.py VERSION index.html ./
CMD ["python", "-Bu", "server.py"]
