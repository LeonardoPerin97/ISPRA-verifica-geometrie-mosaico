# Report regionali con il modello Excel

Il notebook `scripts/verifica_geometrie_report.ipynb` usa il modello `templates/report_verifiche.xlsx`. Il modello e i moduli in `scripts/mosaico_lib` fanno parte del progetto e devono essere disponibili durante la generazione. La creazione dei report usa gli Excel regionali già prodotti dalla verifica; non modifica gli input o le regole geometriche.

## Parametri

| Parametro | Uso |
|---|---|
| `FONTE` | `mosaico`, `trasmessi` o `entrambe` |
| `MODALITA` | `standard` per il comune principale; `secondari` per includere i secondari dichiarati; `finale` per l'esito scelto nell'esecuzione originale |
| `INCLUDI_OK_COMUNE_SECONDARIO` | `True` include nell'elenco anche i casi `OK_COMUNE_SECONDARIO`. `False` elenca soltanto le criticità |

Le cartelle delle modalità standard e secondari rimangono separate da quella del report finale.

## Contenuti

- `descrizione_controlli`: contiene presentazione sintetica, soglia e definizioni degli esiti. La tabella degli esiti inizia alla riga 9.
- `riepilogo`: mostra dati analizzati, esiti, totale dei record con criticità, sovrapposizioni e numero di record elencati. Le percentuali usano il totale dei record controllati.
- `record_da_verificare`: conserva la struttura del modello; nomi dei campi alla riga 1, descrizioni alla riga 2 e dati dalla riga 3.

Nel report `cod_reg` è il codice del procedimento senza il prefisso regionale e il separatore iniziale: per esempio `03_MI027.0005` diventa `MI027.0005`. Negli input della pipeline, `cod_reg` continua a essere il codice della regione. Nel CSV del report il codice della regione è conservato in `codice_regione`, insieme all'ID completo `id_procedi`.

Nel foglio `record_da_verificare`, anche gli ID di `perimetrazione_contenente_reale` sono riportati senza prefisso regionale. Se la cella contiene più ID, il formato si applica a ciascuno e i codici restano separati da punto e virgola.

Il CSV affiancato all'Excel conserva tutti i campi di dettaglio. `tipo_errore` ed `esito_ok` seguono la modalità del report; i valori finali originali rimangono nelle colonne `tipo_errore_finale_originale` ed `esito_ok_finale_originale`. `criticita_report` distingue le criticità dai casi recuperati elencati.

Nel foglio `riepilogo`, la riga sotto i due esiti di punto fuori dalla perimetrazione conta i punti esterni vicini al centroide dell'intera perimetrazione associata. La soglia viene letta dai metadati della verifica ed è di 10 m per impostazione predefinita. Nel foglio `record_da_verificare`, filtra **Punto esterno vicino al centroide** su **Sì** per individuare quei punti. Se il conteggio è **Non disponibile**, riesegui la verifica geometrica con il controllo del centroide attivo e poi il notebook dei report.

I casi `OK_COMUNE_SECONDARIO` sono coerenti. Non devono essere sommati agli errori, anche quando sono inclusi nell'elenco. Gli errori di comune e perimetrazione possono riguardare lo stesso record: il totale delle criticità viene calcolato direttamente sugli esiti, senza sommare i due gruppi.

Il modello definisce i tre fogli, i testi, le larghezze delle colonne, le intestazioni e le descrizioni, le celle unite e i colori. Regione, soglia, conteggi, percentuali e righe dell'elenco sono compilati per ogni esecuzione. Il riepilogo non aggiunge righe di metadati. La riga delle altre criticità viene compilata solo quando il relativo conteggio è maggiore di zero; analogamente viene mostrato il tipo di coordinate non disponibile solo se presente. Fonte e modalità sono quelle scelte nel notebook e restano documentate nei metadati del riepilogo nazionale. Il CSV conserva il dettaglio completo degli esiti.

Il file nazionale `report_regioni_da_riepiloghi.xlsx` contiene riepilogo regionale, errori elementari e metadati.

## Generazione dei report

1. Generare le verifiche per la fonte desiderata e controllarne il completamento.
2. Aprire il notebook `scripts/verifica_geometrie_report.ipynb`.
3. Scegliere fonte e modalità, quindi eseguire le celle.

Le dipendenze sono elencate in `requirements.txt`. I nomi dei tre fogli e la disposizione delle celle del modello sono utilizzati dal codice; si possono personalizzare gli stili mantenendo questa struttura.
