# Étape 1 (jetée après) : on convertit les modèles YOLO au format ONNX avec ultralytics + PyTorch.
# Ces outils sont lourds (~1 Go) : ils ne restent PAS dans l'image finale.
FROM python:3.12-slim AS export
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir ultralytics==8.4.266 onnx onnxslim
WORKDIR /models
# dynamic=True : le même modèle accepte des images de 640 px (mode perf) et de 320 px (mode eco)
RUN for m in yolov8n yolo11n yolov8s; do yolo export model=$m.pt format=onnx dynamic=True imgsz=640; done

# Étape 2 : l'image finale, légère (ONNX Runtime au lieu de PyTorch -> moins de mémoire et d'énergie)
FROM python:3.12-slim
# ffmpeg extrait les images de la vidéo
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Modèle inclus à la construction : le container démarre vite et sans internet
# yolo11n (10 Mo, utilisé par le pipeline) + yolov8n (12 Mo) et yolov8s (43 Mo) pour energie/bench_modeles.py
COPY --from=export /models/yolov8n.onnx /models/yolo11n.onnx /models/yolov8s.onnx /models/
COPY *.py .
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
