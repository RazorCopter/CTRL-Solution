# Excel Controlli Solution — struttura v2 (Progetto DISTINTA / SOTTO-PROGETTO)

Specifica del file importato da *Import Excel* (`/api/v1/imports/batches/preview` → `apply`)
e dal comando `manage.py import_controlli_xlsx`. Codice: `backend/importers/controlli_parser.py`
(lettura e anomalie), `controlli_apply.py` (scrittura), `template_catalog.py` (catalogo).

Il layout v2 è riconosciuto da `A1 = "Progetto DISTINTA"` sullo sheet progetto e da
`A5 = "Codice controllo"` sul foglio `Controlli Template`. I file v1 (senza queste celle)
restano importabili con il comportamento precedente (catalogo 2026.1).

## 1. Fogli

| Foglio | Ruolo |
|---|---|
| `Dati` | Anagrafiche: colonna A = esiti ammessi, colonna C = Uffici Change (`Fornitore - X - Y` = ufficio fornitore). |
| `Istruzioni`, `Modello progetto` | Solo nel file blindato (§7): ignorati dall'import. |
| `Controlli Template` | **Fonte di verità dei controlli** (codice, testo, scopo, priorità). |
| ogni altro foglio | Un progetto (o sotto-progetto) Distinta con le sue sessioni di verifica. |

## 2. Foglio `Controlli Template`

| Cella | Contenuto |
|---|---|
| `A5` | `Codice controllo` (marcatore v2) |
| `A6..An` | Codice controllo (`AA-02`, `DOC-01`, …), univoco |
| `B6..Bn` | Testo della domanda |
| `C6..Cn` | Scopo: `Aderenza architetturale` \| `Documentale` \| `Presidio` \| `Resilienza` |
| `D6..Dn` | Priorità: `BLOCCANTE` \| `NON BLOCCANTE` |

La lista termina alla prima riga con A e B vuote. **L'ordine delle righe è l'ordine dei
controlli negli sheet progetto** (riga template 6 + k ↔ riga sheet 8 + k).

Catalogo (`template_catalog.resolve_catalog`):

1. se una versione pubblicata coincide con il template (stessi codici, scopo, priorità) si usa quella;
2. altrimenti la più recente che contiene tutti i controlli del template con scopo/priorità
   identici (i controlli in più diventano «non applicabili» sul progetto);
3. altrimenti, all'applicazione dell'import, si **crea e pubblica una nuova versione** (`AAAA.N`
   successiva, es. `2026.2`). Testi, procedura ed evidenze sono ereditati dalla versione di base
   (refusi già corretti); codici, ordine, scopo e priorità vengono dal template. L'anteprima mostra
   la versione che verrà creata; il rollback dell'import la elimina se nessun progetto la usa.

I progetti importati (non gestiti in app) già su un catalogo precedente vengono portati sulla
versione del template senza perdere gli esiti: i controlli con lo stesso codice passano alla nuova
definizione, quelli non più previsti diventano «non applicabili».

## 3. Sheet progetto

| Riga | Col. A | Col. B | Col. C | Colonne da D (coppie) |
|---|---|---|---|---|
| 1 | `Progetto DISTINTA` | `<ID SD> <nome Solution Design>` | | |
| 2 | `SOTTO-PROGETTO` | nome sotto-progetto (vuoto se unico) | | |
| 3 | `Attività di controllo` | `Scopo` | `Priorità` | `Esito` \| `Data del Controllo & Note` (o `Esito & Data del Controllo`) |
| 4 | `Data` | | | data della sessione nella colonna Note |
| 5 | `Architetto` | | | architetto della sessione |
| 6 | `PM` | PM di progetto | | PM della sessione |
| 7 | `Ufficio Change` | ufficio di progetto | | ufficio della sessione |
| 8.. | testo controllo (= template) | scopo | priorità | esito \| nota |

Esempio di intestazione:

```
Progetto DISTINTA   1308 Adeguamento ai principi della normativa BCBS239: RISK
SOTTO-PROGETTO      Operational Risk
```

- **Nome progetto in app**: `<nome SD> — <sotto-progetto>` (o solo `<nome SD>`).
- **Sessione** = coppia di colonne `Esito` + `Note` a partire da D. Una sessione senza esiti è
  scartata; con esiti ma senza data valida non è importata (IMP-04); con data futura diventa
  PIANIFICATA (IMP-03). Date ammesse: data Excel, `gg/mm/aaaa`, `aaaa-mm-gg`, `gg/mm/aa`, anche
  con annotazione finale (`01/12/2026 [PRODUZIONE]`).
- **Esiti ammessi**: `Conforme`, `Non conforme`, `Da revisionare`, `Non applicabile`.
- Testo, scopo e priorità delle righe 8.. devono essere **identici al template in tutti gli
  sheet**: le differenze sono segnalate (IMP-17) e vale sempre il template.

## 4. Aggancio sheet → progetto (quadratura con Distinta)

Chiave: **ID SD + SOTTO-PROGETTO** (senza distinzione maiuscole/minuscole).

1. Se B1 ha un ID e la chiave è unica nel file, si cerca il progetto con stessi
   `distinta_sd_id` e `subproject_name`: così la rinomina di uno sheet non crea un duplicato e un
   progetto già collegato a Distinta dall'app viene riconosciuto (se gestito in app resta intatto, IMP-18).
2. Altrimenti (ID assente, chiave ripetuta, file v1) si usa il nome dello sheet (`legacy_sheet_name`).
3. Se nessuno dei due trova un progetto, il progetto viene creato.

Uno sheet non viene importato (`skipped_conflict`) se la chiave corrisponde a più progetti, se il
progetto è già alimentato da un altro sheet dello stesso file o se nome sheet e Distinta puntano
a progetti diversi.

## 5. Verifiche di consistenza

| Regola | Severità | Verifica |
|---|---|---|
| IMP-17 | ERROR | Template: codice mancante/duplicato, scopo o priorità non riconosciuti |
| IMP-17 | WARNING | Sheet: testo/scopo/priorità diversi dal template (per cella + riepilogo per controllo su «(tutti gli sheet)») |
| IMP-17 | INFO | Nuova versione di catalogo generata dal template; progetto migrato di catalogo |
| IMP-19 | ERROR | Stessa chiave Distinta su più sheet; chiave ambigua o in conflitto con il nome sheet |
| IMP-19 | WARNING | B1 vuota o senza ID numerico; stesso ID su più sheet con SOTTO-PROGETTO non sempre valorizzato; ID cambiato |
| IMP-19 | INFO | Spazi superflui in B1; progetto agganciato per Distinta con sheet rinominato |
| IMP-20 | ERROR | Etichette A3..A7 non conformi, righe controllo senza testo, righe oltre l'ultimo controllo |

Le regole IMP-01..16 e IMP-18 restano invariate (vedi `docs/00_DISCOVERY.md` §5.7).

## 7. File blindato per SharePoint

`backend/scripts/blinda_excel.py <origine> <destinazione> --password <pwd> [--sessions 12]`
produce una copia protetta (l'origine non viene toccata):

- allinea testo/scopo/priorità di ogni controllo al template e toglie gli spazi superflui da B1/B2;
- predispone almeno `--sessions` coppie di colonne sessione per sheet (le coppie completamente
  vuote sono ignorate dall'import, senza anomalie);
- menu a tendina: Esito da `Dati!A1:A4`, Ufficio Change da `Dati!C` (B7 e riga 7 delle sessioni);
  avviso se la data in riga 4 non è `gg/mm/aaaa`;
- ogni sheet è protetto: modificabili solo le celle delle sessioni (righe 4–7 della colonna Note,
  righe 8.. di Esito e Note) e B6/B7. Bloccati B1/B2, testi/scopo/priorità dei controlli, intestazioni;
  vietati inserimento/eliminazione di righe e colonne e ordinamenti (consentito il ridimensionamento);
- `Dati`, `Controlli Template` e `Istruzioni` interamente protetti; struttura della cartella
  protetta (nessun foglio aggiunto, rinominato, spostato o eliminato);
- nuovo progetto: l'amministratore rimuove «Proteggi cartella di lavoro», duplica
  «Modello progetto», compila B1/B2 (Revisione → Rimuovi protezione foglio) e riattiva le protezioni.

La protezione di Excel previene modifiche accidentali, non è un controllo di sicurezza (la
password protegge da modifiche, non dalla lettura). Dopo modifiche strutturali dell'amministratore
si può rilanciare lo script sul file sbloccato.

## 6. Stato del file `excel/ControlliSolution_2026.xlsx` (analisi del 24/12/2026)

22 sheet progetto, 13 controlli (AA-02..AA-06, DOC-01/02, PRE-01..04, RES-01/02; AA-01 e PRE-05
non più previsti). Da correggere nell'Excel:

- **`1. BCBS239 Profittability`**: B1 senza ID Distinta (inizia con una tabulazione) → non agganciabile a Distinta.
- **AA-05 / AA-06**: `NON BLOCCANTE` in 14 sheet (da `BCBS239 RISK` a `13.` e `21.`), `BLOCCANTE` nel template e negli sheet 14–20, 22 → vale il template.
- **`21.Prestiti Finalizzati Prexta`**: testi di AA-05, AA-06, DOC-01, DOC-02 nella vecchia formulazione.
- **`4. BCBS239 Operational Risk`**: sessione `G4 = 26/11/2027` (probabile refuso di 26/11/2026) seguita da `I4 = 01/04/2027`.
- 1308 è condiviso correttamente da `BCBS239 RISK` (WAVE-1) e `4. BCBS239 Operational Risk` (Operational Risk); tutti gli altri ID sono univoci.

Aggiornamento: in `ControlliSolution_2026_ok.xlsx` sono stati corretti l'ID di Profittability
(1405) e la data di Operational Risk; priorità AA-05/AA-06 e testi del tab 21 sono allineati da
`blinda_excel.py` in `ControlliSolution_2026_protetto.xlsx`, che non ha più anomalie IMP-17/19/20.
