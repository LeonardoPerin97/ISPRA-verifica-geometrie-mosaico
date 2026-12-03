"""Controlla i notebook; con --scrivi elimina gli output e lo stato di esecuzione.

Non modifica il codice o le celle Markdown. Prima del commit controllare anche
che sorgenti, Markdown e allegati delle celle non contengano dati effettivi.
"""
from pathlib import Path
import argparse
import json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scrivi", action="store_true", help="Rimuove gli output e salva i notebook")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sporchi = []
    for path in sorted((root / "scripts").glob("*.ipynb")):
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cambiato = bool(notebook.get("metadata", {}).pop("widgets", None))
        for cell in notebook.get("cells", []):
            cambiato = bool(cell.get("metadata", {}).pop("execution", None)) or cambiato
            if cell.get("cell_type") == "code":
                cambiato = bool(cell.get("outputs")) or cell.get("execution_count") is not None or cambiato
                cell["outputs"] = []
                cell["execution_count"] = None
        if cambiato:
            sporchi.append(path.name)
            if args.scrivi:
                path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if sporchi:
        print(("Puliti: " if args.scrivi else "Output o stato di esecuzione presenti: ") + ", ".join(sporchi))
        if not args.scrivi:
            print("Eseguire con --scrivi, poi controllare git diff prima del commit.")
            return 1
    else:
        print("Notebook privi di output e stato di esecuzione.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
