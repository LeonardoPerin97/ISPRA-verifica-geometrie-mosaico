# Metodo, regole e output

Per installazione, input e avvio, vedere il [README del progetto](../README.md).

## Output

### Preparazione

Nella cartella `dati_preparati/dati_trasmessi/`:

- `procedimenti_trasmessi.shp`: punti preparati, inclusi i record con geometria nulla.
- `perimetrazioni_trasmesse.shp`: perimetrazioni preparate, con copie identiche riunite e parti geometriche diverse mantenute separate, senza dissolvenza anticipata per ID.
- `procedimenti_trasmessi_tracciabilita.csv` e `perimetrazioni_trasmessi_tracciabilita.csv`: record conservati, provenienza, coordinate originali, CRS e geometrie WKT.
- `controlli_preparazione.xlsx`: file letti/ignorati, record problematici con motivo esplicito, righe del template escluse e copie identiche riunite con le rispettive provenienze.
- `preparazione.json`: stato e copertura dell'ultima preparazione.

Gli shapefile contengono un insieme esplicito di campi brevi per evitare la troncatura automatica dei nomi. Le informazioni complete restano nei CSV. Per punti e perimetrazioni, copie con stessa regione, ID, geometria e attributi di confronto sono riunite in un record: il foglio `duplicati_identici` conserva le copie escluse, il tipo di layer e il riferimento al record mantenuto. Per i punti la chiave comprende anche comune principale, secondari e tipo di coordinate. Gli ID ripetuti con dati diversi o parti poligonali diverse restano distinti. Il controllo dei duplicati è sempre riferito alla stessa regione; i procedimenti reali senza coordinate o CRS sono conservati.

### Analisi esplorativa degli input

`scripts/analisi_esplorativa_input.ipynb` legge direttamente gli shapefile di punti e perimetrazioni di entrambe le fonti indicati nel config. Produce tabelle per regione, conteggi dei valori distinti e mancanti per campo, combinazioni distinte, ID ripetuti, record incompleti e grafici di confronto. I CSV completi sono salvati in `risultati/analisi_esplorativa_input/`.

I riepiloghi separano geometrie nulle, vuote, non vuote presenti una sola volta e non vuote ripetute. `n_geometrie_con_id_diversi` conta direttamente le geometrie condivise da almeno due ID distinti nella stessa regione, fonte e layer. I file `geometrie_ripetute.csv` e `record_geometrie_ripetute.csv` riportano gruppi, ID e record coinvolti. Le geometrie nulle e vuote sono escluse dal confronto di uguaglianza; il solo fatto che le geometrie distinte siano meno degli ID può dipendere anche da questi dati mancanti. La condivisione di una geometria tra ID diversi non determina alcuna fusione automatica.

La sezione CRS mostra, per regione e fonte, CRS dello shapefile, numero di record e ID distinti. Per i trasmessi aggiunge una tabella per regione e CRS di origine usato nella trasformazione, ricavata dai CSV di tracciabilità della preparazione: CRS diversi nella stessa regione occupano righe separate. Sono segnalati CRS assenti/non riconosciuti e CSV di tracciabilità non disponibili. Il numero di ID distinti per CRS può contare lo stesso ID in più gruppi se compare con CRS differenti.

I punti completi richiedono regione, ID, geometria non vuota, comune principale e tipo di coordinate. I secondari restano facoltativi: la loro assenza non rende incompleto il record e non riduce il conteggio della sezione 7. Restano nella chiave per distinguere valori diversi quando presenti. Per le perimetrazioni sono richiesti regione, ID e geometria non vuota; l'assenza di comuni e tipo di coordinate viene documentata nello schema. La geometria è distinta per WKB esatto, nel CRS originale, senza dissolvenze o riparazioni. Zero indica nessun record nello shapefile letto per quella regione, anche quando i preparati hanno copertura regionale parziale.

### Verifiche geometriche

I file regionali `output_XX.xlsx` vengono salvati separatamente in:

- `risultati/output_verifica_geometrie/shapefile_mosaico/`
- `risultati/output_verifica_geometrie/dati_trasmessi/`

Ogni Excel contiene `controlli`, `riepilogo`, `errori_elementari`, `tipi_errore` e `metadati`.

`anomalie_input.xlsx` elenca le perimetrazioni prive di ID o senza un procedimento con ID corrispondente nel sottoinsieme analizzato. Se vengono selezionate alcune regioni, anche le perimetrazioni del report sono limitate a quelle regioni. Senza filtro regionale vengono considerate tutte le perimetrazioni, comprese quelle senza regione attribuibile. Gli eventuali punti senza regione attribuibile vengono conservati in `output_NA.xlsx` quando non è applicato un filtro regionale.

`esecuzione.json` identifica i file dell'ultima esecuzione completa. Report e dashboard leggono questo elenco per evitare di includere output residui di esecuzioni precedenti. Un'esecuzione interrotta durante la scrittura deve essere rieseguita.

I manifest delle esecuzioni conservano impronte SHA-256 dei file rilevanti e del codice di preparazione o verifica, insieme ai parametri usati. La preparazione registra anche le impronte dei layer e dei CSV prodotti. Se gli input trasmessi o i preparati cambiano, le fasi che li consumano chiedono di rigenerarli. Se gli input, il codice o la configurazione della verifica cambiano, i report e il confronto degli esiti chiedono di ripeterla; la dashboard può ancora mostrare i risultati precedenti con un avviso. I manifest storici restano leggibili, ma non permettono di verificare la corrispondenza con gli input attuali.

La scrittura del manifest usa un temporaneo e sostituisce il file solo a scrittura completata. Gli shapefile sono prodotti prima in una cartella temporanea: se la sostituzione dei componenti fallisce, viene tentato il ripristino del layer precedente. Il manifest rimane incompleto fino a quando tutti i preparati sono scritti. Dopo un'interruzione improvvisa durante una scrittura, rigenerare la preparazione.

### Confronti

| Analisi | Cartella o file |
|---|---|
| Punti | `risultati/output_confronto_punti_trasmessi/` |
| Riepilogo punti | `risultati/output_confronto_punti_trasmessi/riepilogo_esito_confronti.xlsx` |
| Aggregati punti | `risultati/output_confronto_punti_trasmessi/riepilogo_aggregato_confronto_punti.xlsx` |
| Perimetrazioni | `risultati/output_confronto_perimetrazioni_trasmesse/` |
| Riepilogo perimetrazioni | `risultati/output_confronto_perimetrazioni_trasmesse/riepilogo_esito_confronti_perimetrazioni.xlsx` |
| Aggregati perimetrazioni | `risultati/output_confronto_perimetrazioni_trasmesse/riepilogo_aggregato_confronto_poligoni.xlsx` |
| Esiti delle verifiche | `risultati/confronto_output_verifica_geometrie_trasmessi_vs_caricati.xlsx` |

I due riepiloghi geometrici includono statistiche **per regione e per regione × CRS di origine dei trasmessi × tipo di coordinate dei trasmessi**. Il CRS di origine resta distinto dal CRS metrico usato nei calcoli; il dettaglio conserva i metadati di entrambe le fonti e segnala i tipi discordanti.

Per i punti, i fogli `distanze_regione` e `distanze_CRS_tipo` riportano distanza minima, mediana, media e massima in metri, numero di ID confrontabili e non confrontabili, presenze in una sola fonte ed esiti entro/oltre la tolleranza. I valori mancanti e gli ID ambigui non vengono sostituiti con zero.

Per i poligoni, `metriche_regione` e `metriche_CRS_tipo` riportano minimo, mediana, media e massimo di aree, differenze assolute e relative, differenza simmetrica, aree esclusive, IoU, sovrapposizione, distanza dei centroidi e Hausdorff. Le righe sono una per metrica; `copertura_regione` e `copertura_CRS_tipo` mostrano i denominatori, le somme delle aree per ID e l'IoU ponderato per area. Il tipo di coordinate, quando assente nel layer poligonale, viene ricavato dal procedimento associato della stessa fonte, indicando la provenienza.

Sono presenti anche `esiti_CRS_tipo` e `descrizione_metriche`, sia nel riepilogo generale sia negli Excel regionali. Un ID con più CRS o tipi rimane in una propria classe con valori separati da `;`, senza essere contato più volte. Le statistiche sono aggiornate rieseguendo i rispettivi notebook; non occorre rigenerare i preparati se non cambiano gli input. Dettagli e significato delle metriche: [RIEPILOGHI_CONFRONTI.md](RIEPILOGHI_CONFRONTI.md).

Entrambi i notebook producono inoltre un Excel aggregato con `conteggi` per regione e categorie di esito, `CRS` per regione/esito/CRS originale dei trasmessi e `distribuzioni` per classi di distanza dei soli esiti diversi. `note` specifica metrica, unità e denominatori. Il numero di procedimenti MOSAICO conta gli ID distinti con almeno un record nella fonte. I casi ambigui e non valutabili restano in categorie separate. Nei punti D è la distanza XY; nei poligoni è Hausdorff. Solo i valori D_* inferiori a 0,001 m sono esposti come zero; statistiche e classificazioni usano le distanze originali. Le ultime celle mostrano istogrammi e distribuzioni cumulate per regione e CRS e li salvano in `distribuzioni_distanze/`. Impostare `MOSTRA_GRAFICI = False` per produrre soltanto gli Excel.

Nei confronti e nei loro riepiloghi, le definizioni CRS riconosciute ed equivalenti a un codice EPSG sono normalizzate prima dei raggruppamenti. Il WKT ETRS89 / UTM 33N dei dati del Friuli diventa `EPSG:25833`, senza creare un gruppo distinto dall'etichetta EPSG. I CRS senza un equivalente riconosciuto conservano la definizione completa; le informazioni mancanti rimangono esplicite. La normalizzazione riguarda i metadati dei confronti e si applica anche ai CSV già preparati: per aggiornare gli Excel basta riavviare il kernel e rieseguire i due notebook di match.

### Report

I file `{cod_reg}-{nome_reg}_elenco_record_da_verificare.xlsx` e i CSV corrispondenti sono salvati in:

- `report/verifica_geometrie/shapefile_mosaico/`
- `report/verifica_geometrie/dati_trasmessi/`

Gli Excel regionali usano il modello `templates/report_verifiche.xlsx`. Contengono i tre fogli `descrizione_controlli`, `riepilogo` e `record_da_verificare`. Le prime due righe dell'elenco contengono i nomi e le descrizioni dei campi; i dati iniziano dalla riga 3. Sono mantenuti testi sintetici, disposizione delle celle, larghezze delle colonne, colori, evidenziazione degli esiti, filtri e blocco delle intestazioni.

Nel report **`cod_reg` è il codice regionale del procedimento**, ottenuto togliendo il prefisso regionale da `id_procedi`: `03_MI027.0005` diventa `MI027.0005`. Negli input di analisi il campo `cod_reg` continua invece a identificare la regione. Il CSV regionale conserva `id_procedi` completo, il codice regionale del procedimento in `cod_reg` e il codice della regione in `codice_regione`. L'esito esposto segue la modalità scelta; l'esito finale originale è conservato in una colonna distinta.

Come nel modello, l'elenco include anche i casi `OK_COMUNE_SECONDARIO`. Questi casi restano tra i procedimenti coerenti e non aumentano il totale delle criticità. Impostare `INCLUDI_OK_COMUNE_SECONDARIO = False` nel notebook per elencare soltanto i casi con criticità. Il riepilogo distingue totale delle criticità, sovrapposizioni tra errori di comune/perimetrazione e numero di righe elencate. Il CSV affiancato mantiene tutti i campi di dettaglio. Nella stessa cartella viene prodotto `report_regioni_da_riepiloghi.xlsx`, che conserva il riepilogo nazionale, gli errori elementari e i metadati.

Nel notebook report, `MODALITA` può essere `finale`, `standard` o `secondari`. Le due modalità aggiuntive vengono salvate nelle rispettive sottocartelle, senza sovrascrivere il report finale.

Il modello deve essere presente nella cartella `templates` quando si esegue il notebook dei report. Dettagli nel [manuale dei report](REPORT_TEMPLATE.md).

## Impostazioni e regole principali

| Impostazione | Valore predefinito |
|---|---|
| CRS di analisi | EPSG:32632, conservato dalla pipeline originale |
| Soglia “fuori vicino” | Distanza ≤ 200 metri |
| Vicinanza al centroide della perimetrazione | Distanza ≤ 10 metri |
| Tolleranza confronto punti | Distanza ≤ 5 metri |
| Tolleranza differenza simmetrica poligoni | ≤ 1 m² |
| Criterio alternativo poligoni | IoU ≥ 0,999 e Hausdorff ≤ 2 metri |
| Comuni secondari nell'esito finale | Inclusi |

Per i punti esterni a un multipoligono o a un poligono non convesso, la verifica calcola la distanza dal centroide dell'intera perimetrazione associata, dopo l'unione delle parti per ID. Il controllo di non convessità include i poligoni con fori. Nel foglio `controlli`, `distanza_da_centroide_perimetrazione_m` riporta la distanza e `punto_esterno_vicino_al_centroide` segnala i casi entro soglia accanto all'esito di contenimento. I campi sono vuoti quando la verifica del centroide non è applicabile, per esempio per punti interni o perimetrazioni incomplete. Il foglio `riepilogo` conta i record segnalati.

La soglia effettiva compare nei `metadati`. Per personalizzarla, aggiungere la chiave `"soglia_centroide_m": 10.0` in `config.json` e impostare il valore desiderato. Il valore predefinito di 10 metri si applica anche alle configurazioni già esistenti.

Il CRS di analisi deve essere proiettato e avere unità in metri. Un CRS assente non viene indovinato: i record trasmessi non trasformabili restano tracciati; i layer MOSAICO/comuni senza CRS richiedono un'impostazione esplicita.

La lettura e le etichette CRS usano il modulo comune `mosaico_lib/crs.py`. Le definizioni WKT, PROJJSON e PROJ sono interpretate integralmente prima di applicare le regole per i nomi noti dei template. Il codice EPSG è usato quando la definizione è equivalente; i CRS personalizzati conservano la definizione completa. `sistema_riferimento` conserva la dichiarazione di origine, mentre `crs_interpretato` e `crs_usato` indicano il CRS riconosciuto e quello effettivamente usato. Anche l'analisi esplorativa normalizza le etichette prima di contare per CRS.

Per i trasmessi, `crs_origine_per_regione` consente di indicare un CRS quando quello originale è assente o non riconosciuto. Per esempio: `"12": "EPSG:32632"`. Usare questa impostazione solo conoscendo il CRS effettivo dei dati.

Per i layer MOSAICO e comuni, `crs_mancante_per_layer` accetta chiavi come `procedimenti_mosaico`, `perimetrazioni_mosaico` e `comuni`.

La ricerca del comune e della perimetrazione contenenti è limitata al sottoinsieme regionale. I comuni sono filtrati tramite `istat_regi` (21 e 22 usano 04), le perimetrazioni tramite il prefisso regionale di `id_procedi`. Gli indici regionali sono creati solo quando servono e riutilizzati. Non viene estesa la ricerca ad altre regioni se non si trova un risultato.

Per i comuni, i nomi delle colonne si configurano in `campi_comuni`; `istat_regi` è necessario per il filtro regionale. Per gli Excel si cercano prima i nomi riconosciuti; in alternativa vengono utilizzate le posizioni del template già impiegate nel codice originale: C per il codice, F per il comune principale, H/I per i secondari, Q per il tipo di coordinate, U/V per Y/X, W per il CRS. La scelta delle colonne è registrata nei controlli di preparazione: verificarla sul proprio template.

Sono conservate le seguenti regole:

- Un punto sul bordo del poligono è considerato interno.
- L'assenza di una perimetrazione non è di per sé un errore.
- Una perimetrazione presente con geometria inutilizzabile viene segnalata.
- Un punto senza geometria utilizzabile non è classificato come OK.
- I comuni secondari possono risolvere soltanto gli errori di comune, mantenendo eventuali problemi di perimetrazione.
- Le riparazioni geometriche si applicano alle copie di analisi, senza modificare i file originali.

Nei controlli vengono sempre conservate tre colonne: `tipo_errore_standard`, `tipo_errore_con_secondari` e `tipo_errore`. Quest'ultima segue `usa_comuni_secondari` nel config, oppure l'opzione CLI `--senza-comuni-secondari`.

## Conteggi e limiti della verifica

La verifica produce **una riga per record di input**. I riepiloghi distinguono il numero di record dal numero di `id_procedi` distinti. I confronti tra fonti producono invece una riga per ID, riportando quanti record sono presenti in ciascuna fonte.

Un ID ripetuto nei punti viene segnalato; se presenta coordinate differenti, il confronto è classificato come ambiguo. Le parti delle perimetrazioni con lo stesso ID vengono aggregate per il controllo. Una geometria ricostruibile solo in parte non viene trattata come completa.

Gli errori elementari possono sovrapporsi nello stesso record: la loro somma non rappresenta il numero di record da verificare.

Le prove riproducibili usano dati sintetici. La verifica sui file regionali e sugli shapefile reali resta necessaria per confermare corrispondenza delle colonne, varianti dei template, copertura dei dati e risultati sostanziali. Vedere [le prove riproducibili](VALIDAZIONE.md).
