# Pubblicare solo il progetto su GitHub

Repository di destinazione: https://github.com/LeonardoPerin97/ISPRA-verifica-geometrie-mosaico

Questa copia è stata preparata dallo ZIP ricevuto. Non è stato eseguito alcun caricamento su GitHub e non è stato possibile verificare dal link il contenuto remoto o la sua cronologia.

## Prima pubblicazione da questa copia

1. Aprire PowerShell, Terminale o Git Bash nella cartella in cui si vuole tenere il repository.
2. Clonare il repository:

   ```bash
   git clone https://github.com/LeonardoPerin97/ISPRA-verifica-geometrie-mosaico.git
   cd ISPRA-verifica-geometrie-mosaico
   ```

   Se è vuoto, l'avviso relativo al repository vuoto è normale. Se viene chiesta l'autenticazione, accedere con il proprio account GitHub usando il metodo proposto da Git/Git Credential Manager.

3. Copiare **il contenuto** della cartella estratta da questo ZIP nella cartella appena clonata: devono apparire subito `README.md`, `scripts`, `templates`, ecc. Non annidare una seconda cartella di progetto. Copiare anche `.gitignore`, senza modificare la cartella `.git` creata dal clone. Non copiare lo ZIP originale da oltre 400 MB di contenuti.
4. Verificare che i notebook siano puliti:

   ```bash
   python tools/pulisci_notebook.py
   ```

   Se segnala output, rimuoverli con `python tools/pulisci_notebook.py --scrivi`. Controllare anche eventuali dati scritti nel codice, nelle celle Markdown o allegati alle celle: il programma pulisce gli output, non li interpreta.

5. Aggiungere solo i componenti del progetto:

   ```bash
   git add .github .gitignore README.md COME_CARICARE_SU_GITHUB.md config.json pytest.ini requirements.txt requirements-dev.txt requirements-verificati-py312.txt scripts documentazione templates tools tests
   git status --short
   git diff --cached --name-only
   git diff --cached --stat
   ```

   Nell'elenco non devono comparire file reali delle cartelle `dati_originali`, `dati_preparati`, `risultati` e `report`. L'unico Excel incluso in questa copia è `templates/report_verifiche.xlsx`, controllato come modello vuoto.

6. Salvare e caricare:

   ```bash
   git commit -m "Aggiunge progetto di verifica geometrie MOSAICO senza dati"
   git push -u origin HEAD
   ```

   `HEAD` indica il ramo locale attuale: il comando non presume che il ramo remoto si chiami `main`. Non usare `--force`.

## Lavorare successivamente con i propri dati

I dati possono rimanere dentro le quattro cartelle locali previste dal progetto. Il `.gitignore` impedisce di aggiungere file nuovi in quelle cartelle. Non occorre cancellarli dal computer. Git non conserva le cartelle vuote: creare i percorsi degli input quando si aggiungono i dati; le cartelle degli output sono create dalla pipeline.

Prima di ogni commit, pulire i notebook se sono stati eseguiti:

```bash
python tools/pulisci_notebook.py --scrivi
python tools/pulisci_notebook.py
git status --short
```

Aggiungere esplicitamente solo i file modificati e controllare `git diff --cached --name-only`, quindi eseguire commit e push.

## Se i dati erano già stati aggiunti a Git

Il `.gitignore` non agisce sui file già tracciati. Per toglierli dall'indice lasciandoli sul computer:

```bash
git rm -r --cached --ignore-unmatch dati_originali dati_preparati risultati report
git status --short
```

Questo comando prepara la rimozione dal prossimo commit; non cancella i dati dalla cronologia. Se il repository contiene già dati in commit precedenti, anche non ancora caricati, non considerarlo una pubblicazione senza dati: occorre controllare la cronologia e scegliere una rimozione mirata prima del push. Una normale cancellazione e un nuovo commit non bastano a rimuovere le copie storiche.

## Cosa contiene questa copia

- Codice Python aggiornato e notebook con output puliti.
- Configurazione di esempio con percorsi relativi e soglie.
- Documentazione e modello Excel vuoto.
- Test con dati sintetici, workflow GitHub Actions e dipendenze per riprodurre le prove.
- `.gitignore` e strumento per eliminare gli output dei notebook.

Riferimenti ufficiali:
- https://docs.github.com/en/get-started/git-basics/ignoring-files
- https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github
