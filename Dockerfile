FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN for d in handlers services data games; do if [ -d "$d" ]; then mv "$d" kawaii/; fi; done
CMD ["python", "run.py"]
