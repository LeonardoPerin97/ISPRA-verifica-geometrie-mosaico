# Validazione della versione attuale

La suite distribuita comprende 17 prove, eseguite con esito positivo su Python 3.12. I dati sintetici sono creati durante l'esecuzione. Copre i conteggi della dashboard, il filtro, la ricerca in mappa e il mantenimento della scheda selezionata durante la prima ricerca, le ricerche successive e il ricaricamento dei dati, gli esiti geometrici, la generazione di report e confronti, il CRS e il riconoscimento di layer privi di geometrie. Verifica anche il comportamento dopo una modifica dei dati o della configurazione e in caso di mancata sostituzione di un manifest.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Per usare le versioni dirette verificate su Python 3.12:

```bash
python -m pip install -r requirements-dev.txt -c requirements-verificati-py312.txt
```

GitHub Actions è configurato per provare Python 3.10 e 3.12 e segnalare eventuali output salvati nei notebook. Il workflow verrà eseguito dopo aver caricato il progetto su GitHub.

Il flusso di preparazione, verifica, report e confronti è stato provato anche su due inquadramenti regionali reali, separatamente dalla suite. Il pacchetto non contiene i dati né gli esiti delle prove reali.
