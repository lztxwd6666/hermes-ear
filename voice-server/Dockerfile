FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EAR_MODELS=/models EAR_DATA=/data
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --timeout 180 --retries 5 -r requirements.txt
COPY ear ./ear
EXPOSE 8090
CMD ["python", "-m", "ear"]
