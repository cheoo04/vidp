"""Mesure de l'énergie consommée par un bout de code (fichier identique dans downscale et animal).

- RAPL (compteur d'énergie du processeur, Linux sur machine physique) s'il est lisible.
  Docker cache /sys/devices/virtual/powercap aux containers : `make bench` le remonte en /rapl
  (fichier energie/rapl.yml) quand la machine a RAPL. RAPL mesure TOUT le processeur ;
- sinon ESTIMATION : énergie (J) = temps CPU utilisé (s) x TDP / nombre de cœurs.
  TDP = puissance max du processeur, à régler avec la variable CPU_TDP_W (défaut 15 W).

    with MesureEnergie() as m:
        ...
    m.resultat()  ->  {"joules": .., "seconds": .., "watts": .., "method": "rapl" | "estimation"}
"""
import os
import time
from pathlib import Path

EMPLACEMENTS_RAPL = [Path("/rapl/intel-rapl/intel-rapl:0"),         # monté par energie/rapl.yml
                     Path("/sys/class/powercap/intel-rapl:0")]      # hors Docker


def _lire(fichier: str) -> int | None:
    for dossier in EMPLACEMENTS_RAPL:
        try:
            return int((dossier / fichier).read_text())
        except (OSError, ValueError):
            continue
    return None


def _lire_rapl() -> int | None:
    return _lire("energy_uj")


def _temps_cpu() -> float:
    # temps CPU de ce programme + de ses processus enfants terminés (ex : ffmpeg)
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


class MesureEnergie:
    def __enter__(self):
        self.rapl0 = _lire_rapl()
        self.cpu0 = _temps_cpu()
        self.t0 = time.monotonic()
        return self

    def __exit__(self, *exc):
        self.secondes = time.monotonic() - self.t0
        rapl1 = _lire_rapl()
        if self.rapl0 is not None and rapl1 is not None:
            self.methode = "rapl"
            ecart = rapl1 - self.rapl0
            if ecart < 0:  # le compteur est revenu à zéro pendant la mesure
                ecart += _lire("max_energy_range_uj") or 0
            self.joules = ecart / 1e6  # microjoules -> joules
        else:
            self.methode = "estimation"
            tdp = float(os.getenv("CPU_TDP_W", "15"))
            self.joules = (_temps_cpu() - self.cpu0) * tdp / (os.cpu_count() or 1)
        return False

    def resultat(self) -> dict:
        watts = self.joules / self.secondes if self.secondes else 0.0
        return {"joules": round(self.joules, 3), "seconds": round(self.secondes, 3),
                "watts": round(watts, 2), "method": self.methode}
