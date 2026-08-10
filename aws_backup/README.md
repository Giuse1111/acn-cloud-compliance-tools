# AWS Backup Probe

Questa probe effettua un controllo automatico e combinato sulla configurazione del servizio **AWS Backup**, per verificare che siano rispettate le policy operative previste principalmente dal requisito **ACN PR.IP-04** (strategia di backup, in particolare riguarda i seguenti requisiti accorpati della Checklist_1: PR.IP-04_1_Oa / PR.IP-04_1_Ob / PR.IP-04_2_O / PR.IP-04_3_C):

>  “I backup delle informazioni aziendali vengono eseguiti, amministrati e verificati periodicamente per garantire riservatezza, 
integrità e disponibilità dei dati. Sono implementate politiche di backup che prevedono la conservazione su più supporti, inclusi 
sistemi locali e cloud, con accesso controllato. Il processo di backup include la verifica periodica del ripristino (test di restore) 
per garantire la continuità operativa e il rispetto degli obiettivi di servizio (SLO). È assicurata la protezione contro accessi non 
autorizzati e la segregazione delle copie di backup per prevenire la compromissione simultanea in caso di attacco.”

La probe è progettata per essere integrata nella piattaforma **Moon Cloud**, ma può essere eseguita anche localmente e in realtà copre parzialmente molti altri requisiti della checklist **Self-Assessment ACN - G. Corasaniti**, eccoli elencati qui di seguito:
* PR.IP-04_1_O / PR.IP-04_2_Oa / PR.IP-04_3_O / PR.IP-04_4_O (Checklist_2)
* PR.IP-04_5_C / PR.IP-04_6_C (Checklist_2)
* PR.DS-01_6_S / PR.DS-01_7_S / PR.DS-01_8_S (Checklist_1)
* A.BC-01_1_O / A.BC-01_2_O (Checklist_1)
* A.BC-01_3_C / A.BC-01_4_S (Checklist_1)
* PR.DS-01_1_O / PR.DS-01_2_O / PR.DS-01_3_O / PR.DS-01_4_O (Checklist_2)
* PR.DS-01_1_O / PR.DS-01_2_O (Checklist_1)
* PR.IP-09_1_C / PR.IP-09_2_C / PR.IP-09_3_C / PR.IP-09_5_C (Checklist_1)
* PR.AC-04_1_O / PR.AC-04_2_O / PR.AC-04_3_O (Checklist_2)

---

## Struttura del progetto

```

aws\_backup/
├── probe/
│   ├── probe.py          # Codice principale della probe
│   ├── input.json        # Input principale 
│   ├── test.json         # Input alternativo per test manuali
│   └── schema.json       # Schema di validazione JSON
├── requirements.txt      # Dipendenze Python (incluso il driver Moon Cloud)
├── Dockerfile            # Containerizzazione per Moon Cloud
└── README.md             # Documentazione del progetto

````

---

## Funzionalità principali

La probe esegue **quattro controlli distinti**, ognuno rappresentato da uno stato della macchina a stati finiti Moon Cloud:

1. **Presenza di backup plan attivi**  
   Verifica che almeno un piano di backup sia stato configurato e contenga regole valide (con retention policy + verifica della segregazione delle copie).

2. **Backup job completati nelle ultime x ore**  
   Controlla che almeno un job di backup sia stato eseguito con successo (`COMPLETED`) nelle ultime x ore dove x è preso in input (di default sarà 24h).

3. **Cifratura attiva sui vault di backup**  
   Controlla che il vault col nome preso in input (di default "Default") sia protetto da una chiave KMS **attiva (Enabled)**.

4. **Verifica la presenza di almeno un recovery point valido per il restore** 
   Eventualmente filtrato per tipo di risorsa (EC2, EBS, RDS…), senza eseguire effettivamente il ripristino.

---

## Input (`input.json`)

Esempio di input configurabile:

```json
{
  "config": {
    "vault_name": "Default",
    "job_time_window_hours": 24,
    "auth_mode": "env",
    "enable_debug": true, 
    "restore_resource_type_filter": "EC2"
  }
}
```

Parametri disponibili:
  **vault_name (string, default: "Default")**: nome del vault da analizzare.

  **job_time_window_hours (integer, default: 24)**: numero di ore da considerare per cercare job completati.

  **auth_mode (string, opzionale)**: campo descrittivo sulla modalità di autenticazione AWS (env, profile, ecc.).

  **enable_debug (boolean, default: false)**: abilita log e metadati aggiuntivi per debugging.

  **restore_resource_type_filter (string, opzionale)**: Filtra i recovery point da considerare in base al tipo di risorsa. Se assente, considera tutte le risorse.  
  Esempi validi: `"EC2"`, `"EBS"`, `"DynamoDB"`, `"RDS"`.

---

## Output

In fase di test locale, l’output della probe viene stampato sulla console.  
In produzione, il risultato viene gestito automaticamente dal driver MoonCloud, quindi **non è necessario salvare alcun file**.

Il risultato finale è strutturato come un oggetto JSON composto da:
- un `integer_result` (0 = superato, 6 = errori),
- un `pretty_result` descrittivo,
- un campo `extra_data` contenente i risultati dettagliati dei controlli eseguiti.

Esempio:

```json
{
  "integer_result": 0,
  "pretty_result": "Tutti i controlli superati",
  "extra_data": {
    "raw": {
      "BackupPlans": {
        "integer_result": 0,
        "pretty_result": "Backup plan attivo rilevato.",
        "raw": {
          "timestamp": "2025-07-01T12:00:00Z",
          "plans": [
            {
              "BackupPlanName": "DefaultBackupPlan",
              "Rules": [ ... ]
            }
          ]
        }
      },
      "BackupJobs": {
        "integer_result": 0,
        "pretty_result": "Job di backup completato nelle ultime 24 ore.",
        "raw": {
          "job_count": 3,
          "last_job_time": "2025-07-01T11:00:00Z"
        }
      },
      "VaultEncryption": {
        "integer_result": 0,
        "pretty_result": "Vault cifrato con KMS key attiva.",
        "raw": {
          "kms_key_id": "arn:aws:kms:eu-west-1:123456789012:key/abc123",
          "is_key_enabled": true
        }
      },
      "RestoreCapability": {
        "integer_result": 0,
        "pretty_result": "Recovery point valido disponibile.",
        "raw": {
          "recovery_point_arn": "arn:aws:backup:...:recovery-point/xyz"
        }
      },
      "auth_mode": {
        "descrizione": "Credenziali AWS fornite tramite modalità: env"
      },
      "debug": {
        "timestamp_esecuzione": "2025-07-01T12:01:00Z",
        "parametri_usati": {
          "vault_name": "Default",
          "job_time_window_hours": 24
        }
      }
    },
    "refined": {
      "cve": []
    }
  }
}
```
Ogni controllo (piani di backup, job recenti, cifratura del vault, recovery point per restore) è eseguito separatamente e produce un proprio integer_result e pretty_result.

Il risultato complessivo sarà 0 solo se tutti i quattro controlli sono superati;
in caso contrario, il valore sarà 6, e i test falliti saranno elencati nel campo failed_tests.

---

## Gestione degli errori

In caso di errore, il file `output.json` conterrà:

* il nome del controllo fallito,
* il relativo `pretty_result`,
* i dettagli dell’eccezione sollevata.

Esempio:

```json
"VaultEncryption": {
  "integer_result": 6,
  "pretty_result": "Errore durante la verifica della cifratura del vault",
  "dettagli": {
    "Details": "Il vault 'Default' non è cifrato: nessuna chiave KMS associata."
  }
}
```

---

## Requisiti (`requirements.txt`)

```txt
# Driver Moon Cloud
git+https://repository.v2.moon-cloud.eu/dev/driver.git@v1.0.0

# AWS SDK
boto3
```

---

## Compatibilità ambientale

* La probe richiede che siano **configurate correttamente le credenziali AWS**, tramite:

  * profili `~/.aws/credentials`
  * variabili d’ambiente (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`)
  * oppure IAM role nel caso di esecuzione su EC2 o container.

## Permessi minimi richiesti (IAM)

Per eseguire correttamente questa probe, l’utente IAM (o il ruolo associato) deve disporre dei seguenti permessi in **sola lettura**:

### Permessi minimi richiesti:

  * backup:ListBackupPlans  
  * backup:GetBackupPlan  
  * backup:ListBackupJobs  
  * backup:ListRecoveryPointsByBackupVault  
  * backup:DescribeBackupVault  
  * kms:DescribeKey

---

## Copertura rispetto al requisito principale ACN PR.IP-04

### Aspetti verificati automaticamente tramite questa probe:
- **Presenza di almeno un backup plan attivo**, con regole e politiche di retention.
- **Esecuzione di backup job completati nelle ultime ore**, secondo una finestra temporale configurabile.
- **Cifratura del vault di backup con chiave KMS attiva**, a garanzia di riservatezza e controllo degli accessi.
- **Presenza di recovery point effettivamente disponibili per il restore**, associati a risorse concrete e in stato valido.
- **Segregazione delle copie di backup tramite CopyAction**, con verifica della replica cross-region o cross-account.

### Aspetti non coperti automaticamente (da documentare separatamente se implementati fuori da AWS Backup):
- Verifica automatizzata del successo dei **test di restore reali** (`start_restore_job()`):  
  Non viene eseguita perché comporterebbe l’attivazione di un ripristino effettivo su risorse produttive, operazione 
  invasiva e potenzialmente rischiosa. La probe si limita a verificare la disponibilità di recovery point validi, come 
  previsto dal ruolo di uno strumento di audit passivo.

- Gestione di **backup locali o su supporti fisici non AWS**, come dischi offline o appliance:  
  Non coperta perché fuori dallo scope delle API AWS Backup. Backup eseguiti su supporti fisici o in ambienti locali 
  richiedono evidenze separate fornite dall’azienda in fase di audit.

- Verifica esplicita dell’**accesso controllato al vault** (IAM policies granulari, audit IAM):  
  Richiede analisi manuale delle policy IAM e non è automatizzabile in modo affidabile via script. Può essere svolta 
  separatamente tramite analisi delle policy o revisione manuale dei permessi.


### Esecuzione locale

Dopo aver configurato l’ambiente:

```bash
python probe.py
```

Il file `input.json` verrà caricato automaticamente. Il risultato verrà scritto in console.