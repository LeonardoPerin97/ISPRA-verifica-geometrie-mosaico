# Riepiloghi del confronto geometrico

Il confronto geometrico produce riepiloghi per regione, esito, CRS di origine e tipo di coordinate. Questa guida descrive i file generati dai notebook di confronto di punti e perimetrazioni.

## Normalizzazione delle etichette CRS

I CRS di origine di entrambe le fonti vengono normalizzati prima dei raggruppamenti e dell'esportazione. Si usa `EPSG:codice` soltanto quando pyproj riconosce un codice e ne conferma l'equivalenza con la definizione originale. Il WKT `UTM_Zone_33_Northern_Hemisphere` con datum ETRS89 e meridiano centrale 15° fornito per il Friuli viene riconosciuto come **EPSG:25833**.

La regola vale per il dettaglio dei confronti, gli Excel regionali, i riepiloghi completi, gli aggregati per CRS e i grafici, sia per i punti sia per i poligoni. Si applica anche quando i CSV di tracciabilità contengono ancora un WKT: non occorre ripetere la preparazione. Le definizioni equivalenti dello stesso ID vengono riunite; EPSG differenti, CRS sconosciuti e valori mancanti restano distinti. Un CRS valido senza un equivalente EPSG conserva la definizione completa.

Nei confronti la normalizzazione riguarda le etichette e i raggruppamenti dei report. Non modifica le geometrie già preparate. Per generare gli Excel eseguire i notebook di confronto.

La gestione del CRS è condivisa anche con la preparazione e l'analisi esplorativa tramite `mosaico_lib/crs.py`. In preparazione, una definizione completa viene letta prima delle regole per le descrizioni dei template. Il parser usa l'intera definizione CRS. Per esempio, lo stesso WKT letto in una cella Excel o in un nodo XML è interpretato come EPSG:25833 e trasformato dal fuso corretto. Le definizioni strutturate invalide non ricevono un codice dedotto dai numeri che contengono. Un CRS assente o ambiguo rimane non riconosciuto, a meno di una correzione esplicita prevista dal config.

I file originali restano intatti. La dichiarazione di origine è conservata nella tracciabilità, mentre le colonne per il CRS riconosciuto e i riepiloghi usano l'etichetta normalizzata. Il WKT può quindi comparire intenzionalmente nelle colonne della dichiarazione originale o per un CRS senza equivalente EPSG.

## Excel aggregati per regione, esito e CRS

La funzione `esegui_confronto_geometrie` produce automaticamente anche `riepilogo_aggregato_confronto_punti.xlsx` oppure `riepilogo_aggregato_confronto_poligoni.xlsx`, nella rispettiva cartella di output. La funzione restituisce il dettaglio del confronto e il riepilogo.

| Scheda | Contenuto |
|---|---|
| `conteggi` | Regione, N PROCEDIMENTI MOSAICO, presenti in entrambe le fonti con esito OK/diverso, presenti solo in MOSAICO, presenti solo nei trasmessi. |
| `CRS` | Regione, Esito, Numero, Crs dati trasmessi, D_min, D_mediana, D_media, D_max. |
| `distribuzioni` | Frequenze, percentuali e percentuali cumulate per classi di distanza, per regione e CRS, per i soli esiti diversi con distanza calcolabile. |
| `note` | Metrica, unità, denominatori, valori mancanti e criterio di esposizione delle piccole distanze. |

I conteggi sono per **ID distinto**, dopo l'aggregazione del confronto; più parti di uno stesso poligono non aumentano N PROCEDIMENTI MOSAICO. Quest'ultimo include gli ID presenti in MOSAICO anche con geometria non utilizzabile e non comprende gli ID presenti solo nei trasmessi. I record senza ID rimangono nel foglio `record_senza_id` del riepilogo completo; il file aggregato ne riporta i numeri nelle note.

Nei poligoni le categorie si chiamano `PRESENTE_IN_ENTRAMBI_GEOMETRIA_OK` e `PRESENTE_IN_ENTRAMBI_GEOMETRIA_DIVERSA`. Se presenti, le categorie non valutabili e ambigue hanno proprie colonne aggiuntive, così nessun procedimento scompare dal riepilogo. Per ogni regione il totale delle categorie meno i presenti solo nei trasmessi corrisponde a N PROCEDIMENTI MOSAICO.

Le statistiche della scheda CRS sono raggruppate per **regione, esito e CRS originale dei trasmessi**, senza suddivisione per tipo di coordinate. Nei punti D è la distanza XY, nei poligoni la **distanza di Hausdorff** tra le unioni per ID. La distanza minima fra aree può essere zero anche con forme diverse e il solo confronto dei centroidi non rileva tutte le differenze di forma; per questo non vengono usate come D dei poligoni.

I valori D_* strettamente inferiori a **0,001 m** sono esportati come zero. Media e mediana sono calcolate sulle distanze originali, prima di applicare questa regola ai risultati. I valori mancanti, negativi, non finiti e non confrontabili sono esclusi dalle statistiche, con celle vuote in assenza di distanze valide. `Numero` conta gli ID del gruppo, anche quando la distanza non è calcolabile. Le soglie che assegnano gli esiti sono definite in `config.json`.

Un ID presente solo in MOSAICO ha `ASSENTE_NELLA_FONTE` nella colonna del CRS trasmesso. Un ID presente nei trasmessi con CRS non documentato ha `NON_DISPONIBILE`. I CRS multipli dello stesso ID rimangono un'unica classe separata da `;`.

Le distribuzioni dell'Excel usano intervalli in metri con estremi 0, 0,001, 1, 5, 10, 25, 50, 100, 200, 500, 1.000 e 5.000, seguiti dalla classe ≥5.000. Ciascun intervallo è chiuso a sinistra e aperto a destra. Le percentuali hanno denominatore pari alle distanze valide del gruppo regione-CRS con esito diverso.

Le sezioni finali dei due notebook mostrano un istogramma e una distribuzione cumulata per ogni coppia regione-CRS con esiti diversi. I grafici sono anche salvati in PNG in `distribuzioni_distanze/`. I gruppi privi di distanze valide non producono immagini. `MOSTRA_GRAFICI = False` disattiva la produzione dei grafici; le distribuzioni numeriche restano nell'Excel. Gli istogrammi scelgono al massimo 40 classi per rappresentare i valori del singolo gruppo; le classi fisse dell'Excel servono invece al confronto tra gruppi.

Le funzioni pubbliche del modulo `mosaico_lib.riepiloghi_match` sono `riepiloghi_match`, `salva_riepilogo_match` e `mostra_distribuzioni_match`.

## Installazione e avvio

Installare le dipendenze seguendo il [README del progetto](../README.md), predisporre gli input e i preparati, quindi eseguire dall'inizio i notebook seguenti.

- `scripts/verifica_match_punti_trasmessi_e_caricati.ipynb`
- `scripts/verifica_match_poligoni_trasmessi_e_caricati.ipynb`

Le chiamate sono `confronto, riepilogo = esegui_confronto_geometrie(cfg, layer="punti")` e l'equivalente con `layer="poligoni"`. Il confronto usa tolleranze e selezione delle regioni definite nel config ed esporta gli Excel descritti in questa guida.

Non occorre ripetere la preparazione se shapefile e CSV di tracciabilità sono già aggiornati. Rieseguire il confronto sovrascrive i suoi file Excel con i risultati dell'esecuzione.

## Raggruppamento e provenienza

I riepiloghi hanno due livelli:

1. `cod_reg`.
2. `cod_reg`, `crs_origine_trasmessi`, `tipo_coordinate_trasmessi`.

Il secondo livello distingue il **CRS di origine dei trasmessi**, precedente alla riproiezione, e il loro tipo di coordinate. Le distanze e le aree sono calcolate nel CRS metrico del config. Questo CRS di analisi è indicato nei parametri e nella colonna `crs_analisi` del dettaglio.

Per i trasmessi, il CRS di origine deriva da `crs_usato`, oppure da `crs_interpretato` se il primo è assente. Se i campi sono presenti ma entrambi mancanti, l'origine rimane `NON_DISPONIBILE`: il CRS uniforme dei preparati non viene usato per attribuire un'origine sconosciuta. Per i layer caricati si conserva il CRS letto dallo shapefile prima di uniformarlo a quello del progetto, compreso un eventuale override esplicito del config.

Il dettaglio conserva i valori di entrambe le fonti:

- `crs_origine_mosaico` e `crs_origine_trasmessi`;
- `coord_conv_mosaico` e `coord_conv_trasmessi`;
- `tipo_coordinate_mosaico` e `tipo_coordinate_trasmessi`;
- `origine_tipo_coordinate_mosaico` e `origine_tipo_coordinate_trasmessi`;
- `tipo_coordinate_discordante`, valorizzato solo se ciascuna fonte ha un solo tipo noto e i due tipi differiscono.

`SI` significa `CONVENZIONALI`, `NO` significa `REALI`. `NON_DISPONIBILE` indica un'informazione mancante nel record presente; `ASSENTE_NELLA_FONTE` indica invece che l'intero ID non è presente in quella fonte.

Se un ID ha più CRS o tipi, l'insieme ordinato è conservato con separatore `;`, per esempio `EPSG:3003;EPSG:32632` o `REALI;CONVENZIONALI`. È una classe distinta: **non si sceglie un valore e non si replica l'ID**. Un valore noto accompagnato da record senza informazione resta distinguibile, ad esempio `EPSG:3003;NON_DISPONIBILE`.

## Punti

Il file `riepilogo_esito_confronti.xlsx` contiene due nuovi fogli statistici:

| Foglio | Raggruppamento |
|---|---|
| `distanze_regione` | Regione |
| `distanze_CRS_tipo` | Regione, CRS di origine e tipo coordinate dei trasmessi |

Le misure sono `distanza_min_m`, `distanza_mediana_m`, `distanza_media_m`, `distanza_max_m`. Una distanza esattamente zero è un valore valido e viene inclusa. La media è aritmetica: ogni ID confrontabile ha peso uno, indipendentemente dal numero di copie dei record di input.

I fogli riportano anche:

| Colonna | Significato |
|---|---|
| `n_procedimenti` | ID presenti in almeno una fonte nel gruppo |
| `n_presenti_entrambi` | ID presenti in entrambe le fonti |
| `n_confrontabili` | ID con distanza calcolabile o, per i poligoni, con geometrie interamente utilizzabili |
| `n_non_confrontabili` | Tutti gli altri ID, compresi quelli presenti in una sola fonte |
| `n_non_valutabili_entrambi` | ID presenti in entrambe ma non confrontabili per geometrie mancanti, incomplete, inutilizzabili o punti ambigui |
| `n_solo_mosaico`, `n_solo_trasmessi` | ID presenti solo nella rispettiva fonte |
| `n_compatibili`, `n_diversi` | ID con esito geometrico rispettivamente entro o oltre le soglie configurate |
| `n_tipo_coordinate_discordante` | ID con un solo tipo noto per fonte e tipo diverso tra le due fonti |

Le statistiche escludono distanze mancanti e non finite. Un gruppo privo di confronti validi ha conteggio zero e celle statistiche vuote. Un ID presente con più posizioni differenti conserva l'esito ambiguo del codice preesistente, senza creare coppie arbitrarie.

## Poligoni

Il file `riepilogo_esito_confronti_perimetrazioni.xlsx` contiene:

| Foglio | Contenuto |
|---|---|
| `copertura_regione` | Conteggi e somme per regione |
| `copertura_CRS_tipo` | Gli stessi conteggi per regione, CRS e tipo coordinate |
| `metriche_regione` | Statistiche per regione, una riga per metrica |
| `metriche_CRS_tipo` | Statistiche per regione, CRS e tipo coordinate, una riga per metrica |

Il confronto usa l'**unione delle parti del singolo ID** in ciascuna fonte. Le riparazioni interessano soltanto le copie di analisi. Un'unione ricostruibile solo parzialmente non entra nelle statistiche come geometria completa.

Il tipo convenzionale/reale è normalmente una proprietà dei punti. Se non è disponibile nel poligono, viene ricavato dai procedimenti associati della stessa fonte. Per i caricati vengono letti soltanto ID e tipo, senza caricare o riproiettare le altre geometrie dei punti; sono mantenuti solo gli ID delle perimetrazioni da confrontare. La provenienza è indicata come `PROCEDIMENTO_ASSOCIATO`. Un tipo presente nel layer poligonale ha precedenza ed è indicato come `LAYER`. In assenza di entrambe le informazioni il tipo resta non disponibile. **Il CRS del poligono non viene ereditato dal punto.**

Per ciascuna metrica sono presenti `n_valori`, `minimo`, `mediana`, `media`, `massimo`, insieme ai denominatori del gruppo. `n_valori` conta i valori finiti effettivamente usati per quella metrica; una divisione non definita non diventa zero. Le medie assegnano lo stesso peso a ciascun ID.

| Metrica | Interpretazione |
|---|---|
| `area_ufficiale_mq`, `area_trasmessa_mq` | Aree delle geometrie aggregate per ID |
| `diff_area_con_segno_mq` | Area trasmessa meno area caricata |
| `diff_area_assoluta_mq` | Valore assoluto della differenza delle aree totali |
| `diff_area_percentuale_su_ufficiale` | Differenza con segno in percentuale dell'area caricata |
| `diff_area_assoluta_percentuale_su_ufficiale` | Differenza assoluta in percentuale dell'area caricata |
| `area_diff_simm_mq` | Area presente in una sola delle due geometrie |
| `diff_simm_percentuale_su_unione` | Differenza simmetrica in percentuale dell'unione: 100 × (1 − IoU) |
| `area_solo_trasmessa_mq` | Area trasmessa esterna alla geometria caricata |
| `area_solo_ufficiale_mq` | Area caricata non coperta dalla geometria trasmessa |
| `area_intersezione_mq`, `area_unione_mq` | Aree comuni e complessivamente coperte dalle due geometrie |
| `iou` | Intersezione/unione, tra 0 e 1; 1 indica coincidenza |
| `overlap_percentuale_su_ufficiale` | Quota dell'area caricata coperta dalla trasmessa |
| `distanza_centroidi_m` | Distanza fra i centroidi |
| `hausdorff_m` | Distanza di Hausdorff delle geometrie, in metri |

**La sola differenza di area non misura la coincidenza:** due quadrati disgiunti di 100 m² hanno differenza delle aree pari a zero, ma differenza simmetrica di 200 m² e IoU pari a zero.

Nei fogli di copertura le colonne `somma_per_id_*` sommano le aree dei confronti validi. Sono somme per procedimento, **non una dissolvenza geografica regionale**: se ID diversi si sovrappongono, le loro aree possono essere contate più volte.

`iou_ponderato_per_area` è la somma delle intersezioni per ID divisa per la somma delle unioni per ID. È distinto dalla media semplice degli IoU; attribuisce più peso ai confronti di maggiore area di unione. Resta vuoto se non ci sono confronti validi.

## Altri fogli e compatibilità

Entrambi i confronti aggiungono `esiti_CRS_tipo`, con conteggi per classe ed esito, e `descrizione_metriche`, con unità e regole. Le stesse tabelle sono incluse anche negli Excel delle singole regioni, filtrate alla regione corrispondente.

I fogli `riepilogo`, `confronto_completo`, `record_senza_id`, `parametri` e il foglio `CRS` del confronto punti sono disponibili. I record senza ID continuano a essere separati: non sono abbinabili tra fonti e non entrano nei conteggi per ID.

Per consultare in memoria le stesse tabelle esportate:

```python
from mosaico_lib.confronti import riepiloghi_confronto

statistiche = riepiloghi_confronto(confronto, layer="punti")
display(statistiche["distanze_CRS_tipo"])
# Per i poligoni: layer="poligoni", tabella "metriche_CRS_tipo".
```
