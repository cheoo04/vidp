FROM python:3.12-slim
# Pas besoin d'installer ffmpeg : faster-whisper lit l'audio avec PyAV, qui l'embarque déjà.
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Le modèle est téléchargé à la CONSTRUCTION de l'image : le container démarre vite et sans internet.
# Placé avant app.py pour que modifier le code ne relance pas le téléchargement (cache Docker).
RUN python -c "from faster_whisper import download_model; download_model('base', output_dir='/models/base')"
ENV WHISPER_MODEL=/models/base
COPY app.py .
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
