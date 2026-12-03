"""Avvio: python scripts/verifica_geometrie.py --fonte entrambe

Percorsi e soglie sono in config.json. I risultati conservano gli esiti con e
senza comuni secondari nello stesso file, senza duplicare gli input.
"""

from pathlib import Path
import argparse

from mosaico_lib.config import carica_config
from mosaico_lib.controlli import esegui_verifica


def main():
    parser = argparse.ArgumentParser(
        description="Verifica geometrie MOSAICO e dati trasmessi"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "config.json",
    )
    parser.add_argument(
        "--fonte", choices=["mosaico", "trasmessi", "entrambe"], default="mosaico"
    )
    parser.add_argument(
        "--regione", nargs="+", help="Codici regionali, per esempio 12 19 21 22"
    )
    parser.add_argument(
        "--senza-comuni-secondari",
        action="store_true",
        help="Usa l'esito standard come esito finale; conserva anche quello con secondari",
    )
    args = parser.parse_args()
    cfg = carica_config(args.config)
    if args.senza_comuni_secondari:
        cfg.valori["_usa_comuni_secondari_config"] = cfg.valori["usa_comuni_secondari"]
        cfg.valori["usa_comuni_secondari"] = False
    esegui_verifica(cfg, args.fonte, args.regione)


if __name__ == "__main__":
    main()
