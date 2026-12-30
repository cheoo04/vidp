"""Comparaison de trois modèles YOLO, tous convertis en ONNX :
  yolov8n (nano, celui du pipeline), yolo11n (nano de nouvelle génération), yolov8s (small, ~3x plus gros).

Pour chaque vidéo de data/bench/, chaque modèle et chaque mode (eco 320 px, perf 640 px), on mesure :
  - l'ÉNERGIE de la détection seule (le downscale est le même pour tous les modèles, on ne le compte pas) ;
  - la JUSTESSE, image par image, grâce au nom du fichier qui dit quel animal est vraiment là :
      bon animal = % d'images où l'animal attendu est trouvé
      erreur     = % d'images où une AUTRE espèce est annoncée (ex : le chat pris pour un chien)

Le nom du fichier doit contenir l'animal : chien/dog, chat/cat, oiseau/bird, cheval/horse, vache/cow…
Lancement (depuis la racine du dépôt) :  make bench-modeles
Résultat : energie/modeles.md + energie/modeles.csv
"""
import csv
import shutil
import statistics

import httpx

from bench import ANIMAL_URL, DATA_DIR, DOWNSCALE_URL, REPETITIONS, SORTIE, VIDEO_EXT, appeler, attendre_services

MODELES = ["yolov8n", "yolo11n", "yolov8s"]
REFERENCE = "yolov8n"
MODES = ["eco", "perf"]
NOMS = {"chien": "dog", "dog": "dog", "chat": "cat", "cat": "cat", "oiseau": "bird", "bird": "bird",
        "cheval": "horse", "horse": "horse", "mouton": "sheep", "sheep": "sheep", "vache": "cow",
        "cow": "cow", "elephant": "elephant", "ours": "bear", "bear": "bear", "zebre": "zebra",
        "zebra": "zebra", "girafe": "giraffe", "giraffe": "giraffe"}


def animal_attendu(nom_fichier: str) -> str | None:
    nom = nom_fichier.lower()
    return next((v for k, v in NOMS.items() if k in nom), None)


def detecter(client: httpx.Client, video, mode: str, modele: str) -> dict:
    r = client.post(f"{ANIMAL_URL}/process", json={"job_id": "bench", "video": str(video)},
                    params={"mode": mode, "modele": modele}, timeout=1800)
    r.raise_for_status()
    return r.json()


def pourcent(n: int, total: int) -> float:
    return round(100 * n / total, 1) if total else 0.0


def main():
    videos = sorted(f for f in (DATA_DIR / "bench").glob("*") if f.suffix.lower() in VIDEO_EXT)
    if not videos:
        raise SystemExit("Aucune vidéo : copiez vos vidéos test dans data/bench/")
    lignes = []
    with httpx.Client() as client:
        attendre_services(client)
        # chargement de chaque modèle avant de mesurer (on ne mesure pas le chargement)
        for modele in MODELES:
            for mode in MODES:
                detecter(client, videos[0], mode, modele)

        for video in videos:
            attendu = animal_attendu(video.name)
            travail = DATA_DIR / "work" / f"bench-{video.stem}"
            travail.mkdir(parents=True, exist_ok=True)
            source = travail / f"source{video.suffix.lower()}"
            shutil.copy(video, source)
            petite = appeler(client, DOWNSCALE_URL, source)["outputs"]["video"]

            for mode in MODES:
                for modele in MODELES:
                    res = [detecter(client, petite, mode, modele) for _ in range(REPETITIONS)]
                    e = [r["energy"] for r in res]
                    detail = res[0]["detail"]
                    n = len(detail)
                    bonnes = sum(1 for img in detail if attendu in img)
                    erreurs = sum(1 for img in detail if any(a != attendu for a in img))
                    trouves = [a["label"] for a in res[0]["metadata"]["animals"]]
                    verdict = "✅" if trouves == [attendu] else ("⚠️" if attendu in trouves else "❌")
                    joules = statistics.mean(x["joules"] for x in e)
                    secondes = statistics.mean(x["seconds"] for x in e)
                    lignes.append({
                        "video": video.name,
                        "attendu": attendu or "?",
                        "mode": mode,
                        "modele": modele,
                        "energie_J": round(joules, 2),
                        "duree_s": round(secondes, 2),
                        "puissance_W": round(joules / secondes, 2) if secondes else 0,
                        "images": n,
                        "bon_animal_%": pourcent(bonnes, n),
                        "erreur_%": pourcent(erreurs, n),
                        "resultat_final": ", ".join(trouves) or "aucun",
                        "verdict": verdict,
                        "methode": e[0]["method"],
                    })
                    print(lignes[-1], flush=True)
            shutil.rmtree(travail)

    SORTIE.mkdir(parents=True, exist_ok=True)
    with (SORTIE / "modeles.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=lignes[0].keys())
        w.writeheader()
        w.writerows(lignes)
    cles = list(lignes[0])
    tableau = ["| " + " | ".join(cles) + " |", "|" + "---|" * len(cles)]
    tableau += ["| " + " | ".join(str(l[c]) for c in cles) + " |" for l in lignes]

    # Synthèse par mode et par modèle, moyenne sur toutes les vidéos ; énergie comparée à yolov8n
    synthese = ["", "| mode | modèle | énergie vs yolov8n | bon animal | erreur | vidéos ✅ |",
                "|---|---|---|---|---|---|"]
    for mode in MODES:
        def choisir(modele):
            return [l for l in lignes if l["mode"] == mode and l["modele"] == modele]

        def moy(modele, cle):
            return statistics.mean(l[cle] for l in choisir(modele))
        for modele in MODELES:
            rapport = moy(modele, "energie_J") / moy(REFERENCE, "energie_J")
            ok = sum(1 for l in choisir(modele) if l["verdict"] == "✅")
            synthese.append(f"| {mode} | {modele} | x{rapport:.2f} | {moy(modele, 'bon_animal_%'):.0f} % | "
                            f"{moy(modele, 'erreur_%'):.0f} % | {ok}/{len(choisir(modele))} |")
    (SORTIE / "modeles.md").write_text("\n".join(tableau + synthese) + "\n")
    print("\n".join(synthese))
    print(f"\nTableaux écrits dans {SORTIE / 'modeles.md'}")


if __name__ == "__main__":
    main()
