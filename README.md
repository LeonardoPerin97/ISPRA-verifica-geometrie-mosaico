# Verifica geometrie MOSAICO

Il progetto verifica la coerenza tra punti dei procedimenti di bonifica, perimetrazioni associate e comuni dichiarati. Confronta inoltre i dati trasmessi dalle Regioni con quelli caricati in MOSAICO per la trasmissione 2024.

Il repository contiene il progetto e il modello Excel vuoto. I dati originali, i preparati e gli esiti si conservano in locale. Per pubblicare il codice vedere [Come caricare su GitHub](COME_CARICARE_SU_GITHUB.md).

## 1. Avvio rapido

1. Aprire la cartella del progetto, quella che contiene `config.json`.
2. Collocare gli input nelle cartelle indicate nella sezione 2.
3. Controllare `config.json`: contiene tutti i percorsi, il CRS e le soglie.
4. Installare le dipendenze, preferibilmente in un ambiente Python dedicato:

   ```bash
   python -m pip install -r requirements.txt
   ```

5. Aprire `scripts/crea_file_complessivi_dati_trasmessi.ipynb` ed eseguire le celle in ordine. Controllare il file `controlli_preparazione.xlsx` prodotto.
6. Dalla radice del progetto avviare la verifica sulle due fonti:

   ```bash
   python scripts/verifica_geometrie.py --fonte entrambe
   ```

7. Per esplorare gli input, aprire `scripts/analisi_esplorativa_input.ipynb`. Eseguire poi i notebook di confronto e report secondo la sezione 4.
8. Per consultare la dashboard:

   ```bash
   python -m streamlit run scripts/verifica_geometrie_dashboard.py
   ```

Nel pannello **Input**, selezionare la fonte. La dashboard legge gli esiti già prodotti, mostrando origine, data e copertura. Il totale dei record comprende anche le righe senza ID; gli ID distinti sono indicati a parte. Se il filtro delle regioni è vuoto, i riepiloghi e la tabella non mostrano righe. La ricerca nella mappa usa tutti i record della fonte, anche fuori dalle regioni filtrate. La scheda selezionata viene conservata nella sessione durante le ricerche per ID e il caricamento della mappa. La dashboard richiede Streamlit 1.55 o successivo, incluso nelle dipendenze del progetto.

Gli indicatori della dashboard distinguono i seguenti gruppi.

| Indicatore | Record inclusi |
|---|---|
| **Record controllati** | Tutte le righe analizzate, anche prive di ID. Gli ID distinti e i record senza ID sono indicati separatamente. |
| **OK** | Esiti `OK` e `OK_COMUNE_SECONDARIO`. Il numero dei casi risolti tramite comuni secondari è mostrato accanto agli indicatori. |
| **Con errori o anomalie** | Ogni altro esito, compresi problemi di posizione, ID mancanti o duplicati, comuni non trovati e geometrie mancanti, non valide o incomplete. |

Le percentuali degli indicatori usano il totale dei record controllati nelle regioni selezionate. Un record può avere più criticità e comparire in più categorie nella tabella delle singole criticità.

Il numero di righe nei report esportati dipende dalla modalità scelta nel notebook. Con `INCLUDI_OK_COMUNE_SECONDARIO = True`, l'elenco comprende anche i casi risolti tramite comuni secondari. Questi record sono conteggiati tra gli OK della dashboard. La sezione **Come leggere gli esiti e i report** riporta queste definizioni anche nell'interfaccia.

Lo sfondo cartografico della dashboard usa **OpenStreetMap**, senza chiave API. Per visualizzarlo il browser deve poter accedere a Internet. I punti, i comuni e le perimetrazioni continuano a provenire dai file locali della fonte selezionata.

Per lavorare su una sola fonte usare `--fonte mosaico` oppure `--fonte trasmessi`. Per selezionare alcune regioni:

```bash
python scripts/verifica_geometrie.py --fonte mosaico --regione 12 19
```

Il notebook di preparazione può avviare le verifiche direttamente da Jupyter impostando `AVVIA_VERIFICHE = True` nell'ultima cella. In questo caso devono essere disponibili anche gli input MOSAICO e comuni.

## 2. Cartelle e dati originali

I percorsi relativi partono dalla cartella contenente `config.json`, indipendentemente dalla cartella da cui si avvia lo script. I notebook riconoscono la radice partendo dalla propria cartella di lavoro; se Jupyter viene avviato altrove, impostare `RADICE_PROGETTO` nella prima cella di codice.

| Percorso | Contenuto |
|---|---|
| `README.md` | Istruzioni principali |
| `config.json` | Percorsi, soglie e impostazioni condivise |
| `dati_originali/dati_trasmessi/` | Una sottocartella per Regione, con Excel, XML, shapefile e ZIP originali |
| `dati_originali/shapefile_mosaico/procedimenti/Procedimenti_01genn2024.shp` | Punti dei procedimenti caricati in MOSAICO |
| `dati_originali/shapefile_mosaico/perimetrazioni/Perimetrazioni_01genn2024.shp` | Perimetrazioni caricate in MOSAICO |
| `dati_originali/shapefile_mosaico/comuni/Comuni_01genn2024.shp` | Comuni di fonte ISTAT usati come riferimento |
| `dati_preparati/dati_trasmessi/` | Shapefile preparati, tracciabilità CSV e controlli della preparazione |
| `scripts/` | Due script Python, sette notebook e modulo condiviso |
| `documentazione/` | Metodi, output, report e validazione della versione corrente |
| `risultati/` | Output completi delle verifiche e dei confronti |
| `report/` | Riepiloghi ed elenchi dei record da verificare |
| `tests/` | Prove riproducibili con dati sintetici |

Conservare ogni shapefile insieme ai suoi file di accompagnamento, in particolare `.shx`, `.dbf` e `.prj`. Non modificare i dati originali per adattarli all'analisi: modificare i percorsi o le impostazioni nel config.

Le sottocartelle regionali possono chiamarsi, per esempio, `12_Lazio` o `Lazio`. Se un nome non viene riconosciuto, indicarlo esplicitamente in `cartelle_regioni`. In presenza di più cartelle candidate la lettura si interrompe invece di sceglierne una arbitrariamente.

## 3. File da utilizzare

| File in `scripts/` | Funzione |
|---|---|
| `crea_file_complessivi_dati_trasmessi.ipynb` | Legge e prepara punti e perimetrazioni trasmessi |
| `analisi_esplorativa_input.ipynb` | Conta per regione record, ID, geometrie e combinazioni distinte/non nulle nei quattro shapefile di input; confronta trasmessi e caricati |
| `verifica_geometrie.py` | Verifica punti rispetto a comuni e perimetrazioni, per una fonte o entrambe |
| `verifica_match_punti_trasmessi_e_caricati.ipynb` | Confronta i punti delle due fonti per ID |
| `verifica_match_poligoni_trasmessi_e_caricati.ipynb` | Confronta le perimetrazioni delle due fonti per ID |
| `confronto_output_trasmessi_vs_caricati.ipynb` | Confronta gli esiti delle verifiche geometriche |
| `verifica_geometrie_report.ipynb` | Produce report regionali CSV/Excel e riepilogo nazionale |
| `verifica_geometrie_plot.ipynb` | Visualizza punto, perimetrazione e comuni di un procedimento |
| `verifica_geometrie_dashboard.py` | Dashboard con filtri, tabelle, grafici, download e mappe |

`scripts/mosaico_lib/` contiene le funzioni condivise. È parte del progetto e va mantenuta insieme agli script; non occorre eseguirne i file singolarmente.

## 4. Sequenza di lavoro

| Fase | Operazione | Input necessario |
|---|---|---|
| 1 | Preparazione dei dati trasmessi | Cartelle regionali originali |
| 1b | Analisi esplorativa degli input | Shapefile preparati dei trasmessi e/o shapefile MOSAICO; non richiede il layer dei comuni |
| 2 | Verifica geometrica | Punti, perimetrazioni e comuni della fonte scelta |
| 3a | Confronto diretto dei punti | Punti MOSAICO e CSV di tracciabilità della fase 1 |
| 3b | Confronto diretto delle perimetrazioni | Perimetrazioni MOSAICO e CSV di tracciabilità della fase 1 |
| 4 | Confronto degli esiti | Risultati della fase 2 per entrambe le fonti, con impostazioni compatibili |
| 5 | Report | Risultati della fase 2 per la fonte scelta |
| 6 | Dashboard e mappe | Risultati e, per le mappe, layer della fonte scelta |

Le fasi 3a e 3b sono indipendenti dalla fase 2. Per impostazione predefinita riusano i dati già letti e trasformati nella fase 1. Nei due notebook si può impostare `USA_PREPARATI = False` per rileggere direttamente i file originali.

I report non richiedono l'esecuzione dei confronti. Quando cambiano i dati trasmessi o le impostazioni della preparazione, rieseguire la fase 1 prima delle analisi successive.

## Documentazione e test

- [Metodi, regole e output](documentazione/METODO_E_OUTPUT.md)
- [Confronti e significato delle metriche](documentazione/RIEPILOGHI_CONFRONTI.md)
- [Validazione e prove riproducibili](documentazione/VALIDAZIONE.md)
- [Report regionali e modello Excel](documentazione/REPORT_TEMPLATE.md)

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

La suite usa solo dati sintetici creati durante l'esecuzione. Per replicare le versioni dirette provate su Python 3.12, aggiungere `-c requirements-verificati-py312.txt` al comando di installazione.
