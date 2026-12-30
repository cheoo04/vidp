| video | attendu | mode | modele | energie_J | duree_s | puissance_W | images | bon_animal_% | erreur_% | resultat_final | verdict | methode |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| chat.mp4 | cat | eco | yolov8n | 15.09 | 1.16 | 12.97 | 25 | 44.0 | 48.0 | dog, cat | ⚠️ | rapl |
| chat.mp4 | cat | eco | yolo11n | 14.14 | 1.06 | 13.35 | 25 | 56.0 | 40.0 | dog, cat | ⚠️ | rapl |
| chat.mp4 | cat | eco | yolov8s | 33.93 | 2.85 | 11.89 | 25 | 52.0 | 40.0 | cat, dog | ⚠️ | rapl |
| chat.mp4 | cat | perf | yolov8n | 41.75 | 2.48 | 16.8 | 25 | 36.0 | 8.0 | cat, dog | ⚠️ | rapl |
| chat.mp4 | cat | perf | yolo11n | 35.83 | 2.28 | 15.71 | 25 | 32.0 | 40.0 | cat, dog | ⚠️ | rapl |
| chat.mp4 | cat | perf | yolov8s | 87.46 | 4.82 | 18.14 | 25 | 40.0 | 48.0 | cat, dog | ⚠️ | rapl |
| chien.mp4 | dog | eco | yolov8n | 8.37 | 0.62 | 13.52 | 11 | 63.6 | 9.1 | dog | ✅ | rapl |
| chien.mp4 | dog | eco | yolo11n | 7.89 | 0.56 | 13.97 | 11 | 63.6 | 0.0 | dog | ✅ | rapl |
| chien.mp4 | dog | eco | yolov8s | 16.5 | 1.35 | 12.23 | 11 | 100.0 | 0.0 | dog | ✅ | rapl |
| chien.mp4 | dog | perf | yolov8n | 18.71 | 1.07 | 17.46 | 11 | 36.4 | 0.0 | dog | ✅ | rapl |
| chien.mp4 | dog | perf | yolo11n | 17.17 | 1.06 | 16.24 | 11 | 36.4 | 0.0 | dog | ✅ | rapl |
| chien.mp4 | dog | perf | yolov8s | 42.58 | 2.48 | 17.16 | 11 | 100.0 | 0.0 | dog | ✅ | rapl |
| oiseau.mp4 | bird | eco | yolov8n | 19.31 | 1.17 | 16.51 | 22 | 95.5 | 0.0 | bird | ✅ | rapl |
| oiseau.mp4 | bird | eco | yolo11n | 17.8 | 1.11 | 16.08 | 22 | 100.0 | 0.0 | bird | ✅ | rapl |
| oiseau.mp4 | bird | eco | yolov8s | 35.8 | 2.67 | 13.42 | 22 | 100.0 | 0.0 | bird | ✅ | rapl |
| oiseau.mp4 | bird | perf | yolov8n | 40.35 | 2.27 | 17.75 | 22 | 95.5 | 0.0 | bird | ✅ | rapl |
| oiseau.mp4 | bird | perf | yolo11n | 35.56 | 2.17 | 16.37 | 22 | 100.0 | 0.0 | bird | ✅ | rapl |
| oiseau.mp4 | bird | perf | yolov8s | 91.11 | 5.33 | 17.08 | 22 | 100.0 | 0.0 | bird | ✅ | rapl |

| mode | modèle | énergie vs yolov8n | bon animal | erreur | vidéos ✅ |
|---|---|---|---|---|---|
| eco | yolov8n | x1.00 | 68 % | 19 % | 2/3 |
| eco | yolo11n | x0.93 | 73 % | 13 % | 2/3 |
| eco | yolov8s | x2.02 | 84 % | 13 % | 2/3 |
| perf | yolov8n | x1.00 | 56 % | 3 % | 2/3 |
| perf | yolo11n | x0.88 | 56 % | 13 % | 2/3 |
| perf | yolov8s | x2.19 | 80 % | 16 % | 2/3 |
