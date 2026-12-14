# Hugging Face Space (SDK: Docker). Spaces expect the app on port 7860.
FROM python:3.11-slim
RUN useradd -m app
WORKDIR /home/app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY trocr_reader.py app.py ./
USER app
ENV HF_HOME=/home/app/.cache TROCR_MODEL=microsoft/trocr-base-handwritten
# Download the model at build time, so a woken Space doesn't wait for it.
RUN python -c "from trocr_reader import TrocrReader; TrocrReader()"
EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
